-- Only nearby rows become meshes and collision surfaces. A playlist index
-- always identifies the same road, even after an audio decoder skips a file.
local mode=io.load(io.relative('live.txt'))
local radio=mode:match(' radio$')~=nil
local rolling=mode:find(' rolling ',1,true)~=nil
local worlds=tonumber(mode:match(' (%d+) radio$'))
local station=worlds and ac.connect({ac.StructItem.key('Map2LapRadio'),
  station=ac.StructItem.string(64), data=ac.StructItem.string(512)}, false, ac.SharedNamespace.TrackScript)
local shuffle=radio or mode:match(' shuffle$')~=nil
-- The first 48 two-metre intervals belong to the KN5 grid. Use the same
-- length for shuffle sections so a join can land on any section boundary.
local gridEnd,span=48,48
local signal = ac.connect({ac.StructItem.key('Map2LapLiveRoad'),
  energy=ac.StructItem.float(), bass=ac.StructItem.float(), remaining=ac.StructItem.float(), active=ac.StructItem.boolean()},
  false, ac.SharedNamespace.TrackScript)
local clock = shuffle and ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()},
  false, ac.SharedNamespace.TrackScript)
local meter = ac.connect({ac.StructItem.key('Map2LapSpaceEnergy'),
  energy=ac.StructItem.float(), active=ac.StructItem.boolean(), underwater=ac.StructItem.boolean(),
  sky=ac.StructItem.float(), ox=ac.StructItem.float(), oy=ac.StructItem.float(), oz=ac.StructItem.float(),
  cosine=ac.StructItem.float(), sine=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
local snow = ac.connect({ac.StructItem.key('Map2LapIce'),
  outside=ac.StructItem.boolean(),underwater=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
local field = ac.connect({ac.StructItem.key('Map2LapLiveField'),
  active=ac.StructItem.boolean(), ax=ac.StructItem.float(), ay=ac.StructItem.float(), az=ac.StructItem.float(),
  bx=ac.StructItem.float(), by=ac.StructItem.float(), bz=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
local root = ac.findNodes('trackRoot:yes')
local templates = {song_road=ac.findMeshes('1ROAD_live')}
local pieces,energy={},0
if oil then oil.pieces=pieces end

local function csvRow(line)
  local row={}
  for n in line:gmatch('[^,]+') do row[#row+1]=tonumber(n) or n end
  return row
end

local function reader(id)
  local stem=id==0 and 'live' or 'live_'..id
  return {id=id,rows={},sites={},road=io.load(io.relative(stem..'.csv')):gmatch('[^\r\n]+'),
    scenery=io.load(io.relative(stem..'_world.csv')):gmatch('[^\r\n]+')}
end

-- Parse the next song over many frames. Drop the text once its rows are indexed.
local function read(plan,budget)
  while budget>0 do
    local line=plan.road and plan.road()
    local road=line~=nil
    if not road then
      plan.road=nil
      line=plan.scenery()
      if not line then
        plan.scenery=nil
        plan.prefix=plan.id==0 and 'live_' or 'live_'..plan.world..'_'
        plan.wet=plan.world=='city' or plan.world=='ocean' or plan.world=='ice'
        return plan
      end
    end
    local row=csvRow(line)
    if road then
      plan.rows[#plan.rows+1]=row
    elseif not plan.world then
      plan.world,plan.colour=row[1],rgb(4*row[2],4*row[3],4*row[4])
    else
      local i=row[1]
      if plan.world=='ice' and row[3]~=0 and row[10] then
        -- The last column is the Blender snow skirt radius. Mark the adjacent
        -- two-metre rows for the level pad, including its 12 m feathered rim.
        local reach=math.ceil((row[10]+12)/2)
        for k=math.max(0,i-reach),math.min(#plan.rows-1,i+reach) do
          plan.rows[k+1].pad={site=row,delta=i-k}
        end
      end
      plan.sites[i]=plan.sites[i] or {}
      table.insert(plan.sites[i],row)
    end
    budget=budget-1
  end
end
local original=read(reader(0),math.huge)
local rows=original.rows
-- Four profiles share the plan view. Keep the chosen bank and grade
-- independent of the current world's shoulders, textures and scenery.
local heights={[0]=rows}
if worlds then
  for i=1,3 do
    local data=io.load(io.relative('live_height_'..i..'.csv'))
    local profile={}
    for line in data:gmatch('[^\r\n]+') do profile[#profile+1]=csvRow(line) end
    heights[i]=profile
  end
end
-- Only completed packets can supply a new leg. Parse a few rows per
-- frame so reading the four new profiles never stalls the audio thread.
local feed={age=0,revision=0}
local function pollRadio(dt)
  feed.age=feed.age+dt
  if not feed.lines then
    if feed.age<.5 then return end
    feed.age=0
    local revision=tonumber(io.load(io.relative('live_revision.txt')))
    if not revision or revision<=feed.revision then return end
    local data=io.load(io.relative('live_turns.csv'))
    if not data then return end
    feed.lines=data:gmatch('[^\r\n]+')
    feed.pending,feed.nextID,feed.n={[0]={},{},{},{}},revision,0
  end
  for _=1,16 do
    local line=feed.lines()
    if not line then
      if feed.n==#rows then
        feed.latest,feed.revision=feed.pending,feed.nextID
      end
      feed.pending,feed.lines=nil,nil
      return
    end
    local row=csvRow(line)
    if #row~=46 or feed.n>=#rows then feed.lines=nil; return end
    for _,v in ipairs(row) do
      if type(v)~='number' then feed.lines=nil; return end
    end
    feed.n=feed.n+1
    for profile=0,3 do
      local r={unpack(row,10*profile+1,10*profile+10)}
      for j=11,16 do r[j]=row[j+30] end
      feed.pending[profile][feed.n]=r
    end
  end
end

local steps=#rows-1
local count=1+math.ceil((steps-gridEnd)/span)
local function boundary(i)
  if i==0 then return 0 end
  return gridEnd+math.floor((i-1)*(steps-gridEnd)/(count-1))
end

local function materials(plan)
  if plan.world~='space' then
    local key='live_ground'..(plan.world==original.world and '' or '_'..plan.world)
    if not templates[key] then
      templates[key]=ac.findMeshes('nocol_'..key)
      templates[key]:setVisible(false)
    end
    plan.ground=key
    if plan.world=='ice' and not templates.live_icefall then
      templates.live_icefall=ac.findMeshes('nocol_live_icefall')
      templates.live_icefall:setVisible(false)
    end
  end
  plan.deck='song_road'
  if plan.wet~=original.wet then
    plan.deck='live_alternate'
    templates.live_alternate=ac.findMeshes('nocol_live_alternate')
    templates.live_alternate:setVisible(false)
  end
end
materials(original)
local sea=(shuffle or original.world=='ocean') and ac.findMeshes('nocol_aquarium_water')
local water
-- Ocean can arrive later. Give its shell a camera anchor independent of the
-- night sky, including when both meshes survived KN5 optimisation.
if sea and sea:size()>0 then
  water=root:createNode('M2L_MOVING_WATER')
  sea:setParent(water)
end
local currentWater,panorama=0,nil
local marine={}
if streamingOcean then
  for line in io.load(io.relative('live_swim.csv')):gmatch('[^\r\n]+') do
    local r=csvRow(line)
    local path=marine[r[1]] or {omega=r[2],beat=r[3],phase=r[4],radius=r[5],fish={}}
    path.fish[#path.fish+1]={unpack(r,6)}
    marine[r[1]]=path
  end
  local grid={}
  if original.world=='ocean' then ocean.surface(grid,templates.song_road,false) end
  local otherDraw=script.draw3D
  function script.draw3D()
    if otherDraw then otherDraw() end
    if not meter.underwater then return end
    if water then ocean.water(sea,panorama) end
    ocean.draw(grid)
    for _,piece in pairs(pieces) do ocean.draw(piece) end
  end
end
local function skyAt(leg,plan)
  meter.sky=leg.id
  meter.ox,meter.oy,meter.oz=leg.x,leg.y,leg.z
  meter.cosine,meter.sine=leg.c,leg.s
  meter.underwater=plan.world=='ocean'
  if shuffle then
    if meter.underwater and currentWater~=leg.id then
      local path=leg.id==0 and 'live_water.jpg' or 'live_'..leg.id..'_water.jpg'
      panorama=io.relative(path)
      sea:setMaterialTexture('txDiffuse',panorama)
      currentWater=leg.id
    end
    sea:setVisible(meter.underwater)
  end
end

-- Store a small transform and a cut per visited leg. Large row tables are
-- needed only for nearby legs and the next recording, including in reverse.
local legs,plans,loading,transition
local function startLeg(id,first,x,y,z,c,s,d)
  local plan=plans[id]
  local last=math.floor((#plan.rows-1)/span)*span
  legs[#legs+1]={id=id,first=first,cut=first+last,x=x,y=y,z=z,c=c,s=s,d=d}
end
local phrases={}
local rotation
local function resetLegs()
  phrases={}
  rotation={age=0,front=0}
  legs,plans,loading,transition={},{[0]=original},nil,nil
  startLeg(0,0,0,0,0,1,0,0)
  skyAt(legs[1],original)
end
resetLegs()

local function legAt(i)
  for j=#legs,1,-1 do
    local leg=legs[j]
    if i>=leg.first then
      if not plans[leg.id] then
        local plan=read(reader(leg.id),math.huge)
        materials(plan)
        plans[leg.id]=plan
      end
      return leg,plans[leg.id],j
    end
  end
end

-- Leave any bank, grade and lane taper continuously. The integral of the
-- smoothstep grade reaches a level tangent one section (96 m) down the straight.
local function straight(r,n,deck)
  local fx,fy,fz=r[9]*r[7]-r[10]*r[6],r[10]*r[5]-r[8]*r[7],r[8]*r[6]-r[9]*r[5]
  local h=math.sqrt(fx*fx+fz*fz)
  local c,s=-fz/h,fx/h
  local t=math.min(1,n/span)
  local a=t*t*(3-2*t)
  local b=1-a
  local dy=2*span*fy/h*(t-t^3+.5*t^4)
  local d=2*n
  local entry=rows[1]
  -- Rotate the axes instead of shrinking the half-width through a roll.
  local width=math.sqrt(r[5]^2+r[6]^2+r[7]^2)
  local grade=b*fy/h
  local rise=1/math.sqrt(1+grade^2)
  local roll=b*math.atan2(r[6],width*r[9])
  local cr,sr=math.cos(roll),math.sin(roll)
  local w=b*width+a*entry[5]
  local ux,uz=-s*grade*rise,c*grade*rise
  return {r[1]+d,r[2]+s*d,r[3]+dy,r[4]-c*d,
    w*(c*cr+ux*sr),w*rise*sr,w*(s*cr+uz*sr),
    ux*cr-c*sr,rise*cr,uz*cr-s*sr,b*deck[11]+a*entry[11],b*deck[12]+a*entry[12],deck[13],deck[14],deck[15],deck[16],deck[17]}
end

-- Freeze the on-air levels the first time a pair of sections is built.
-- A smooth 192 m arc returns to zero offset and slope at both ends.
-- Limit the shift to one half lane and the extra gradient to about 1%.
local function broadcast(index,x,y,z,rx,ry,rz)
  local n=index-gridEnd
  if n<=0 then return x,y,z end
  local length=2*span
  local j=math.floor(n/length)
  local t=n%length/length
  if t==0 then return x,y,z end
  local pair=phrases[j]
  if not pair then
    local level=signal.active and signal.energy or 0
    pair={level*(2*signal.bass-1)*2,level*.55}
    phrases[j]=pair
  end
  local weight=math.sin(math.pi*t)^4
  local side=weight*pair[1]/math.sqrt(rx*rx+ry*ry+rz*rz)
  return x+rx*side,y+ry*side+weight*pair[2],z+rz*side
end

local function chainSample(index)
  local leg,plan=legAt(index)
  local at=math.min(index,leg.cut)-leg.first+1
  local deck=leg.strip and leg.strip[at] or plan.rows[at]
  local r=leg.strip and deck or leg.profile and heights[leg.profile][at] or deck
  if index>leg.cut then
    r=straight(r,index-leg.cut,deck)
    deck=r
  end
  local c,s=leg.c,leg.s
  local x,y,z=r[2],r[3],r[4]
  local rx,ry,rz,ux,uy,uz=r[5],r[6],r[7],r[8],r[9],r[10]
  -- A repeated radio strip mirrors both the direction and the bank.
  if leg.mirror then x,ry,rz,ux=-x,-ry,-rz,-ux end
  if radio then x,y,z=broadcast(index,x,y,z,rx,ry,rz) end
  return leg.x+c*x-s*z,leg.y+y,leg.z+s*x+c*z,
    c*rx-s*rz,ry,s*rx+c*rz,c*ux-s*uz,uy,s*ux+c*uz,leg.d+r[1],deck
end

-- Append each open Route in its predecessor's
-- exit frame. The geometric sum lets reversing recover any pass directly.
local finish=rows[#rows]
local turn=math.atan2(finish[7],finish[5])
local function sample(index)
  if shuffle then return chainSample(index) end
  local lap=math.floor(index/steps)
  local r=rows[index%steps+1]
  if lap==0 then
    return r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],r[10],r[1],r
  end
  local angle=turn*lap
  local c,s=math.cos(angle),math.sin(angle)
  local scale=turn==0 and lap or math.sin(angle/2)/math.sin(turn/2)
  local a,b=scale*math.cos((angle-turn)/2),scale*math.sin((angle-turn)/2)
  return a*finish[2]-b*finish[4]+c*r[2]-s*r[4],lap*finish[3]+r[3],b*finish[2]+a*finish[4]+s*r[2]+c*r[4],
    c*r[5]-s*r[7],r[6],s*r[5]+c*r[7],c*r[8]-s*r[10],r[9],s*r[8]+c*r[10],lap*finish[1]+r[1],r
end

local function grid(length,strips,reverse)
  local indices = {}
  local width = strips+1
  for i=0,length-1 do
    for j=0,strips-1 do
      local k=i*width+j
      local a,b=k+1,k+width
      if reverse then a,b=b,a end
      local n=#indices
      indices[n+1],indices[n+2],indices[n+3]=k,a,b
      indices[n+4],indices[n+5],indices[n+6]=a,k+width+1,b
    end
  end
  return indices
end
local faces={}

local function mesh(piece,name,vertices,faces,normal,uv)
  local v,idx=ac.VertexBuffer(#vertices),ac.IndicesBuffer(#faces)
  for j,p in ipairs(vertices) do v[j]=ac.MeshVertex(p,normal[j],uv[j]) end
  for j,n in ipairs(faces) do idx[j]=n end
  local ref=root:createMesh('nocol_'..name..'_'..#piece.graphics..'_'..piece.index,name,v,idx)
  piece.graphics[#piece.graphics+1]=ref
  ref:setMaterialsFrom(templates[name])
  if piece.plan.world=='ocean' and (name==piece.plan.deck or name==piece.plan.ground) then
    ocean.surface(piece,ref,name==piece.plan.ground)
  end
end

-- Road, shoulder and runoff meet on identical vertices across the bank.
-- The two sides can have different amounts of room in a Route hairpin.
local function fieldAt(leg,i,r,side)
  local width=r[side<0 and 15 or 16]*r[17]
  if not leg then return width end
  -- Return to a common shoulder beside the garages. Open the next
  -- song's runoff gradually under the roof, even at a City/planet join.
  local t=math.max(0,math.min(1,1-(i-leg.cut)/span))
  if leg.first>0 and not leg.continuous then
    local exit=leg.first+(leg.incoming and span or 0)
    t=math.min(t,math.max(0,(i-exit)/span))
  end
  return width*t*t*(3-2*t)
end

-- Stream the near wall to the Space contact effect. Two samples either
-- side cover the car body, even with its centre between two road rows.
local function wallPoint(i,side)
  local x,y,z,rx,ry,rz,_,_,_,_,r=sample(i)
  local width=fieldAt(shuffle and legAt(i),i,r,side)
  local offset=side*(1+(1.8+width)/math.sqrt(rx*rx+ry*ry+rz*rz))
  return x+offset*rx,y+offset*ry,z+offset*rz
end

local function updateField(i,pos)
  local plan=original
  if shuffle then plan=select(2,legAt(i)) end
  field.active=plan.world=='space'
  if not field.active then return end
  local x,_,z,rx,_,rz=sample(i)
  local side=(pos.x-x)*rx+(pos.z-z)*rz<0 and -1 or 1
  field.ax,field.ay,field.az=wallPoint(math.max(0,i-2),side)
  field.bx,field.by,field.bz=wallPoint(i+2,side)
end

local function strip()
  return {v={},idx={},normal={},uv={}}
end

local function line(s,a,b,normal,u0,v0,u1,v1)
  local n=#s.v
  s.v[n+1],s.v[n+2]=a,b
  s.normal[n+1],s.normal[n+2]=normal,normal
  s.uv[n+1],s.uv[n+2]=vec2(u0,v0),vec2(u1,v1)
end

local function join(s,base,length,side,widths)
  -- A taper ends in one triangle. Embree should never get a zero-area face.
  local pattern=grid(length,1,side<0)
  for j,k in ipairs(pattern) do
    -- The first triangle uses the near edge, the second the far edge.
    -- A tunnel can close several rows in the middle of a section.
    local row=widths and math.floor((j-1)/6)+((j-1)%6<3 and 1 or 2)
    if not widths or widths[row]>0 then
      s.idx[#s.idx+1]=base+k
    end
  end
end

local function draw(piece,name,s)
  if not templates[name] then
    templates[name]=ac.findMeshes('nocol_'..name)
    templates[name]:setVisible(false)
  end
  mesh(piece,name,s.v,s.idx,s.normal,s.uv)
end

-- Match the banked runoff projection in songground.snow_uv.
local function snowUV(p)
  local x,z=p.x,p.z
  return (.8*x+.6*z+2.6*math.sin(z/12+x/23))/16,(.6*x-.8*z+3.1*math.cos(x/17-z/19))/16
end

local function edges(piece,first,length)
  local world=piece.plan.world
  local city,space=world=='city',world=='space'
  local shoulder,gravel,walls,front,cap=strip(),strip(),strip(),strip(),strip()
  for _,side in ipairs({-1,1}) do
    local base=#shoulder.v
    local rim,lipFace=space and strip(),space and strip()
    local widths={}
    for i=first,first+length do
      local x,y,z,rx,ry,rz,nx,ny,nz,d,r=sample(i)
      local half=math.sqrt(rx*rx+ry*ry+rz*rz)
      local scale=side/half
      local dx,dy,dz=rx*scale,ry*scale,rz*scale
      local up=vec3(nx,ny,nz)
      local width=fieldAt(piece.leg,i,r,side)
      widths[i-first+1]=width
      local a=vec3(x+side*rx,y+side*ry,z+side*rz)
      local b=vec3(a.x+dx*1.8,a.y+dy*1.8,a.z+dz*1.8)
      local p=vec3(b.x+dx*width,b.y+dy*width,b.z+dz*width)
      line(shoulder,a,b,up,0,-d/3.6,1,-d/3.6)
      if world=='ice' then
        local u,v=snowUV(b)
        line(gravel,b,p,up,u,v,snowUV(p))
      else
        line(gravel,b,p,up,b.x/16,-b.z/16,p.x/16,-p.z/16)
      end
      local inward=vec3(-dx,0,-dz)
      local bottom=vec3(p.x,p.y-.4,p.z)
      local top=vec3(p.x,p.y+1.05,p.z)
      line(walls,bottom,city and top or vec3(p.x,p.y+6,p.z),inward,0,0,0,0)
      if space then
        local lip=vec3(b.x+nx*.015,b.y+ny*.015,b.z+nz*.015)
        line(lipFace,lip,vec3(b.x-nx*.28,b.y-ny*.28,b.z-nz*.28),vec3(dx,dy,dz),0,0,1,0)
        line(rim,vec3(lip.x-.14*dx,lip.y-.14*dy,lip.z-.14*dz),lip,up,0,0,1,0)
      else
        local u=city and d/4 or -side*i/4
        -- Four consecutive two-metre protection panels occupy the bottom
        -- printed row of the same Mars atlas as the offline barriers.
        line(front,city and bottom or p,top,inward,u,city and -1 or .748,u,city and 0 or .626)
        line(cap,top,vec3(p.x+.24*dx,p.y+1.05,p.z+.24*dz),up,u,city and -.06 or .898,u,city and -.16 or .898)
      end
    end
    join(shoulder,base,length,side)
    join(walls,base,length,side)
    join(gravel,base,length,side,widths)
    if space then
      join(rim,0,length,side)
      join(lipFace,0,length,side)
      local material=side<0 and 'live_rim_left' or 'live_rim_right'
      draw(piece,material,rim)
      draw(piece,material,lipFace)
    else
      join(front,base,length,side)
      join(cap,base,length,side)
    end
  end
  draw(piece,'live_shoulder',shoulder)
  if not space then
    local material=city and 'live_concrete' or 'live_barrier'
    draw(piece,material,front)
    draw(piece,material,cap)
    if #gravel.idx>0 then draw(piece,piece.plan.ground,gravel) end
  end
  if piece.index==0 then return end
  local data=piece.collision
  data.shoulder,data.walls=shoulder.v,walls.v
  data.sideFaces=shoulder.idx
  if #gravel.idx>0 then data.gravel,data.gravelFaces=gravel.v,gravel.idx end
end

local function banks(piece,first,length)
  local world=piece.plan.world
  -- A bank starts below the rail and stops inside its free half of the bend.
  -- Lower the outer edge into the valley so neighbouring slopes meet below the road.
  local vertices,normals,uv,indices={},{},{},{}
  local glacier=world=='ice'
  local desert=world=='desert'
  local strips=(glacier or desert) and 12 or 5
  local metres=piece.plan.rows[#piece.plan.rows][1]
  for _,side in ipairs({-1,1}) do
    local base=#vertices
    for _,k in ipairs(grid(length,strips,side<0)) do indices[#indices+1]=base+k end
    for i=first,first+length do
      local x,y,z,rx,ry,rz,_,_,_,d,r=sample(i)
      local extent=r[side<0 and 13 or 14]
      local rim=side*(1+(1.8+fieldAt(piece.leg,i,r,side))/math.sqrt(rx*rx+ry*ry+rz*rz))
      local scale=side/math.sqrt(rx*rx+rz*rz)
      local phase=r[1]/metres*2*math.pi
      local wave=.6+.24*math.sin(phase*13+side)+.16*math.cos(phase*27)
      local pad=glacier and r.pad
      local level
      if pad and pad.site[3]==side then
        local at=i+pad.delta
        local _,py,_,a,b,c,_,_,_,_,centre=sample(at)
        local width=1.8+fieldAt(piece.leg,at,centre,side)
        level=py+b*side*(1+width/math.sqrt(a*a+b*b+c*c))
      end
      for j=0,strips do
        local u=j/strips
        local offset=extent*u
        local slope=world=='city' and 0 or math.max(0,u-.28)*wave
        if world=='ocean' then
          -- A low shelf leaves the mouths of the corals and pipes above the
          -- sand. Tall valley walls would swallow the whole reef on wide banks.
          slope=.04*math.max(0,u-.28)*wave
        elseif desert then
          -- Integer cycles close the lap. Dunes give way to a flat pan and broken shelves.
          local region=math.sin(phase*math.max(1,math.floor(metres/810+.5))+side*.6)
          local drift=phase*math.max(1,math.floor(metres/145+.5))
          local wave=(drift/(2*math.pi)+u*1.7+.23*math.cos(drift+side))%1
          local dune=.22*math.min(wave/.73,(1-wave)/.27)
          local shelf=.21+.18*math.sin(3*drift+u*2)+.18*math.cos(drift)
          local stone=math.max(0,region)
          slope=math.max(0,math.min(1,(offset-12)/19))*math.max(.06,1+math.min(0,region))*
            (dune*(1-stone)+math.max(0,shelf)*stone+.25*u*u)
        elseif glacier then
          -- Integer cycles meet at the lap seam. Vary crest spacing in metres,
          -- so a long song keeps the same gullies and sharp summits as a short one.
          local ridge=phase*math.floor(metres/118+.5)+side*2.7
          local flutes=phase*math.floor(metres/43+.5)+side
          local fold=math.sin(ridge+u*4+math.cos(flutes)*.55)+.43*math.cos(flutes+u*9)
          local peaks=math.abs(math.sin(fold*2+phase*math.floor(metres/25+.5)))
          slope=.09*math.sin(u*6)^2+math.max(0,u-.18)*(.39+.62*wave+.34*fold+.17*peaks)
        end
        if piece.leg then
          -- Let the hills fall away beside the garages and rise gradually
          -- past the next portal, without exposed vertical terrain edges.
          local fade=math.min(1,math.max(0,1-(i-piece.leg.cut)/span))
          if piece.leg.first>0 and not piece.leg.continuous then fade=math.min(fade,(i-piece.leg.first)/span) end
          slope=slope*fade
        end
        local dy=offset*slope
        if level then
          local radius=math.sqrt((offset-pad.site[4])^2+(2*pad.delta)^2)
          local w=math.min(1,math.max(0,1-(radius-pad.site[10])/12))*math.min(1,offset/5)
          dy=dy+(level-y-rim*ry-dy)*w*w*(3-2*w)
        end
        vertices[#vertices+1]=vec3(x+rx*(rim+scale*offset),y+rim*ry+dy-.12,z+rz*(rim+scale*offset))
        normals[#normals+1]=vec3(-rx*scale*slope,1,-rz*scale*slope)
        if glacier then
          -- Fit even the widest bank inside one icefall. Drift across the
          -- sheet along the road, with different strata on either side.
          uv[#uv+1]=vec2((offset+.45*dy)/210+.19*side+.09*math.sin(d/63),-d/247+.14*u+.31*side)
        else
          uv[#uv+1]=vec2(offset/16,-d/16)
        end
      end
    end
  end
  mesh(piece,glacier and 'live_icefall' or piece.plan.ground,vertices,indices,normals,uv)
end

local unavailable={}
local function modelPath(plan,name)
  if name=='extractor' or name=='garages' or name=='stand' or name=='gate' or name=='bore' then return 'live_'..name..'.kn5' end
  return plan.prefix..name..'.kn5'
end

local function display(piece)
  local sign=piece.sign
  local units=sign.leg.units
  if units~=sign.shown then
    sign.mesh:setMaterialTexture('txDiffuse',io.relative('live_join_'..units..'_'..sign.side..'.png'))
    sign.shown=units
  end
end

local function mount(piece,index,t)
  local _,name,sign,offset,rise,sx,sy,sz,yaw=unpack(t)
  local world=piece.plan.world
  local exit=world=='ice' and name=='portal' and t[10]%2==0
  local path=modelPath(piece.plan,exit and 'exit' or name)
  if unavailable[path] then return end
  local x,y,z,rx,ry,rz,ux,uy,uz,_,r=sample(index)
  local half=math.sqrt(rx*rx+ry*ry+rz*rz)
  local orbitalModel=world=='space' and name:sub(1,4)=='orb_'
  if orbitalModel then
    rx,ry,rz=rx/half,ry/half,rz/half
    local left,right=fieldAt(piece.leg,index,r,-1),fieldAt(piece.leg,index,r,1)
    local shift=sign*(half+1.8+(sign<0 and left or right)+offset)
    x,y,z=x+rx*shift+ux*rise,y+ry*shift+uy*rise,z+rz*shift+uz*rise
    if name=='orb_cradle' or name=='orb_wheel' then
      local size=math.max(1,(half+1.8+math.max(left,right)+2)/22)
      sx,sy,sz=size,size,size
    elseif name=='orb_mirror' then
      -- Same downward cant as songspace.TILT, about the banked right axis.
      local k=1/math.sqrt(1+.17^2)
      ux,uy,uz=k*(ux+.17*(ry*uz-rz*uy)),k*(uy+.17*(rz*ux-rx*uz)),k*(uz+.17*(rx*uy-ry*ux))
    end
  elseif sign==0 and world=='ocean' and marine[name] then
    -- Keep the orbit horizontal above the roof, even on a banked curve.
    local h=math.sqrt(rx*rx+rz*rz)
    rx,ry,rz,ux,uy,uz=rx/h,0,rz/h,0,1,0
    y=y+rise
  elseif sign~=0 then
    if piece.leg and piece.leg.strip and offset>r[sign<0 and 13 or 14] then return end
    -- Stand buildings and trees upright on grades. The tunnel instead follows the bank.
    local h=math.sqrt(rx*rx+rz*rz)
    local rim=sign*(1+(1.8+fieldAt(piece.leg,index,r,sign))/half)
    x,y,z=x+rx*(rim+sign*offset/h),y+rim*ry+rise,z+rz*(rim+sign*offset/h)
    rx,ry,rz,ux,uy,uz=rx/h,0,rz/h,0,1,0
  else
    rx,ry,rz=rx/half,ry/half,rz/half
    if name=='fan' and world=='ice' then
      x,y,z=x+rx*offset,y+ry*offset,z+rz*offset
    end
    if world=='desert' and name~='fan' and name~='bore' and name~='gate' and name~='extractor' then
      sx=(half+1.8)/7
    elseif piece.leg and piece.leg.strip and (name=='bay' or name=='portal') then
      sx=world=='ocean' and (half+4)/21 or (half+1.8)/7
    end
    local arch=world=='alien' and name~='bore' and name~='gate' and name~='extractor'
    if arch or world=='ice' and (name=='bay' or name=='portal') then
      -- The 40 m reference opening includes both aprons. Refit after a mirrored radio join.
      local left,right=fieldAt(piece.leg,index,r,-1),fieldAt(piece.leg,index,r,1)
      local shift=(right-left)/2
      x,y,z=x+rx*shift,y+ry*shift,z+rz*shift
      sx=(half+1.8+(left+right)/2)/20
    elseif world=='ocean' and name~='bore' and name~='gate' and name~='extractor' then
      -- Only the continuous glass aquarium encloses the whole reef apron.
      local left,right=fieldAt(piece.leg,index,r,-1),fieldAt(piece.leg,index,r,1)
      local shift=(right-left)/2
      x,y,z=x+rx*shift,y+ry*shift,z+rz*shift
      sx=(half+4+1.8+(left+right)/2)/21
    end
  end
  local bx,by,bz=ry*uz-rz*uy,rz*ux-rx*uz,rx*uy-ry*ux
  local c,s=math.cos(yaw),math.sin(yaw)
  local transform=mat4x4(vec4((rx*c-bx*s)*sx,(ry*c-by*s)*sx,(rz*c-bz*s)*sx,0),
    vec4(ux*sy,uy*sy,uz*sy,0),vec4((bx*c+rx*s)*sz,(by*c+ry*s)*sz,(bz*c+rz*s)*sz,0),vec4(x,y,z,1))
  local ref=assert(root:loadKN5(path),'Missing live '..name)
  table.insert(piece.graphics,ref)
  if orbitalModel then
    orbital.mount(piece,ref,name,t[10])
  elseif name=='station' or name=='geyser' then
    piece.turntable=ref:findNodes(name=='station' and 'M2L_RADAR_?' or 'M2L_PLUME_?')
  elseif name=='fan' or name=='extractor' then
    table.insert(piece.rotors,ref:findNodes('M2L_ROTOR_?'))
  elseif name=='portal' or name=='gate' then
    local screen=ref:findMeshes('nocol_music_portal_sign')
    screen:ensureUniqueMaterials()
    if name=='gate' then
      piece.sign={mesh=screen,leg=t[10]==0 and piece.leg or piece.leg.previous,side=t[10]}
      display(piece)
    else
      local stem=piece.plan.id==0 and 'live' or 'live_'..piece.plan.id
      screen:setMaterialTexture('txDiffuse',io.relative(stem..'_sign_'..t[10]..'.png'))
    end
  end
  local matrix=ref:getTransformationRaw()
  matrix:set(transform)
  if world=='desert' then
    if name=='pump' then
      oil.mount(piece,'pump',x,y,z,index,ref)
    elseif name=='scree' then
      oil.mount(piece,'sand',x,y,z,index)
    elseif name=='flare' or name=='left_flare' then
      local arm=(name=='flare' and 10.15 or -10.15)*sx
      oil.mount(piece,'flare',x+rx*arm+ux*20,y+ry*arm+uy*20,z+rz*arm+uz*20,index)
    end
  end
  if name=='medusa' then
    piece.shoals=piece.shoals or {}
    table.insert(piece.shoals,{mesh=ref:findMeshes('nocol_live_medusa'),x=x,z=z,phase=index*1.72})
  end
  if world=='ocean' then
    local path=marine[name]
    if path then
      piece.swimmers=piece.swimmers or {}
      table.insert(piece.swimmers,{mesh=ref:findMeshes('nocol_live_'..name),kind=name,x=0,z=0,
        worldX=x,worldZ=z,radius=path.radius,fish=path.fish,omega=path.omega,beat=path.beat,phase=path.phase+index})
    elseif name=='kelp' or name=='seagrass' then
      ocean.plant(piece,ref:findMeshes('nocol_live_'..name),x,z)
    end
  end
  if world=='space' and name:find('route') then
    table.insert(piece.floating,{matrix=matrix,y=y,phase=t[1]})
  end
  if name=='bore' or world=='ice' and name=='bay' then
    -- Pooled roofs are invisible to collision rays. Keep the actual banked
    -- volume until this piece is retired, including across radio joins.
    local halfWidth=(name=='bore' and 7 or 20)*sx
    local function covered(camera)
      local dx,dy,dz=camera.x-x,camera.y-y,camera.z-z
      return math.abs(dx*bx+dy*by+dz*bz)<=9*sz and math.abs(dx*rx+dy*ry+dz*rz)<=halfWidth
        and math.abs(dx*ux+dy*uy+dz*uz)<12
    end
    table.insert(piece.roofs,covered)
  end
  local function pool(side,height)
    local light=ac.LightSource()
    table.insert(piece.graphics,light)
    if world=='ice' and name=='bay' then
      light.position=vec3(x+rx*side+ux*height,y+ry*side+uy*height,z+rz*side+uz*height)
    else
      light.position=vec3(x+rx*side,y+height,z+rz*side)
    end
    light.direction=vec3(0,-1,0)
    light.color=name=='bore' and rgb(1.9,2.9,4) or piece.plan.colour
    light.range,light.spot=26,145
    -- Match the 300–400 m fade of City road reflections on an installed track.
    if world=='city' then light.fadeAt,light.fadeSmooth=400,100
    else light.fadeAt,light.fadeSmooth=145,55 end
    light.shadows=false
  end
  if name=='bay' and world=='ice' then
    pool(-2.7*sx,8.6)
    pool(2.7*sx,8.6)
  elseif name=='lamp' or name=='bore' or name=='bay' and (world~='ocean' or index%3==0) then
    pool(-sign*3,name=='lamp' and (world=='city' and 8.7 or 5.85) or 6.6)
  end
end

local ice=false
local elapsed,shaft,vertical=0,vec3(0,0,1),vec3(0,1,0)
function script.frameBegin(dt,gameDT)
  if water then water:setPosition(sim.cameraPosition) end
  elapsed=elapsed+gameDT
  if oil then oil.time=elapsed end
  if streamingOcean then ocean.step(gameDT) end
  if orbital then orbital.step(gameDT,energy) end
  -- Match the 48 rpm bearings in map2lap_turbines.lua. Only loaded fans rotate.
  local angle=elapsed*.8*2*math.pi%(2*math.pi)
  local outside=ice
  for _,piece in pairs(pieces) do
    if outside then
      for _,covered in ipairs(piece.roofs) do
        if covered(sim.cameraPosition) then outside=false; break end
      end
    end
    for _,bearing in ipairs(piece.rotors) do bearing:setRotation(shaft,angle) end
    if oil then oil.move(piece) end
    if piece.orbital then orbital.move(piece) end
    if piece.turntable then piece.turntable:setRotation(vertical,elapsed*.28) end
    if piece.sign then display(piece) end
    if piece.plants then ocean.move(piece) end
    if piece.swimmers then
      for _,s in ipairs(piece.swimmers) do swim.move(s,gameDT,car.position) end
    end
    if piece.shoals then
      for _,s in ipairs(piece.shoals) do medusa.move(s,gameDT) end
    end
    for _,item in ipairs(piece.floating) do
      item.matrix.position.y=item.y+math.sin(elapsed*.52+item.phase)*(.7+.4*energy)
    end
  end
  snow.outside,snow.underwater=outside,meter.underwater
end

-- Keep a continuous opaque roof across the change of sky. Each 18 m
-- bay covers eight 2 m intervals, overlapping the next on a bank or bend.
local function tunnel(piece,first,last,entrance,exit)
  local function add(i,name,side)
    local _,_,_,rx,ry,rz=sample(i)
    local width=math.sqrt(rx*rx+ry*ry+rz*rz)
    local scale=name=='extractor' and 1 or (width+1.8)/7
    table.insert(piece.queue,{i,{0,name,0,0,0,scale,1,1,0,side}})
  end
  if entrance then add(first,'gate',0) end
  for i=first+4,last-1,8 do
    add(i,'bore')
    if (i-first)%32==12 then add(i,'extractor') end
  end
  if exit then add(last,'gate',1) end
end

local function decorate(piece,first,length)
  if piece.plan.ground then banks(piece,first,length) end
  if piece.leg and piece.leg.incoming and first==piece.leg.first then
    tunnel(piece,first,first+length,false,true)
    return
  end
  if piece.leg and first>=piece.leg.cut then
    -- The first 96 m settle the grade. Both models fit in the two
    -- level sections that follow, anchored on opposite sides of the rails.
    if piece.leg.pits and first==piece.leg.cut+2*span then
      local middle=first-span/4
      table.insert(piece.queue,{middle,{0,'garages',1,.15,0,1,1,.75,0}})
      table.insert(piece.queue,{middle,{0,'stand',-1,.15,0,1,1,1,0}})
    end
    local entry=piece.leg.tunnel
    if entry and first+length>entry then
      tunnel(piece,math.max(first,entry),first+length,first<=entry,false)
    end
    return
  end
  for i=first,first+length-1 do
    local list
    if not shuffle then
      list=original.sites[i%steps]
    else
      list=piece.plan.sites[i-piece.leg.first]
    end
    if list then
      for _,t in ipairs(list) do table.insert(piece.queue,{i,t}) end
    end
  end
end

local function build(piece,first,length)
  local road,up,uv={},{},{}
  if not faces[length] then faces[length]=grid(length,8) end
  local deckFaces=faces[length]
  for row=0,length do
    local x,y,z,rx,ry,rz,nx,ny,nz,d,plan=sample(first+row)
    local u0,u1=plan[11],plan[12]
    local n=vec3(nx,ny,nz)
    for j=0,8 do
      local across=j/4-1
      road[#road+1]=vec3(x+rx*across,y+ry*across,z+rz*across)
      up[#up+1],uv[#uv+1]=n,vec2(u0+(u1-u0)*j/8,-d/16)
    end
  end
  mesh(piece,piece.plan.deck,road,deckFaces,up,uv)
  piece.collision={road=road,faces=deckFaces}
end

-- CSP commits live Embree changes asynchronously. Keep insertions and
-- removals in separate updates, with the next batch waiting a frame.
local cooldown=0
local pendingRemoval={}
local retained={}
local rebuilding=false
local confirming
local function register(piece)
  local data=piece.collision
  piece.road=assert(physics.addTrackSurface(data.road,data.faces,'ROAD'))
  piece.shoulder=assert(physics.addTrackSurface(data.shoulder,data.sideFaces,'ROAD'))
  if data.gravel then piece.gravel=assert(physics.addTrackSurface(data.gravel,data.gravelFaces,'GRAVEL')) end
  piece.walls=assert(physics.addTrackSurface(data.walls,data.sideFaces,'WALL'))
  -- Probe a triangle interior so neither the preceding section nor a
  -- shared edge can satisfy the test for the new surface.
  local v=data.road
  local k=math.floor((#v/9-1)/2)*9+5
  local a,b,c=v[k],v[k+1],v[k+9]
  confirming={origin=vec3((a.x+b.x+c.x)/3,(a.y+b.y+c.y)/3+3,(a.z+b.z+c.z)/3),age=0,index=piece.index}
  cooldown=2
end

local function retire(piece)
  if not piece.road then return end
  -- Keep the source arrays and handles alive across the asynchronous commit.
  retained[#retained+1]={piece.collision,piece.road,piece.shoulder,piece.walls,piece.gravel}
  piece.road()
  if piece.walls then piece.walls() end
  if piece.shoulder then piece.shoulder() end
  if piece.gravel then piece.gravel() end
  piece.road,piece.walls,piece.shoulder,piece.gravel=nil,nil,nil,nil
  cooldown=2
end

local function remove(i)
  local piece=pieces[i]
  rebuilding=true
  if piece.road then pendingRemoval[#pendingRemoval+1]=piece end
  if piece.orbital then orbital.remove(piece) end
  -- A pending physics retirement must not retain disposed visual buffers.
  piece.swimmers,piece.plants,piece.surfaces,piece.shoals=nil,nil,nil,nil
  for _,ref in ipairs(piece.graphics) do ref:dispose() end
  pieces[i]=nil
end

local function releasePending()
  for _,piece in ipairs(pendingRemoval) do retire(piece) end
  pendingRemoval={}
end

local cursor, failed, starting=0,false,true
local function clearAhead(index)
  for i in pairs(pieces) do if i*span>=index then remove(i) end end
end

-- The last bay of a transfer is the first section of the incoming song.
local function setLength(leg,index)
  leg.units=math.min(24,math.max(3,2*(index+span-leg.tunnel)/span))
end

local function appendLeg(id,index,profile)
  local x,y,z,rx,_,rz,_,_,_,d=chainSample(index)
  local width=math.sqrt(rx*rx+rz*rz)
  clearAhead(index)
  local previous=legs[#legs]
  startLeg(id,index,x,y,z,rx/width,rz/width,d)
  local leg=legs[#legs]
  leg.profile=profile
  leg.continuous=index==previous.cut
  if rolling and previous.tunnel then
    -- Reuse the level three-lane launch strip under the last 96 m of
    -- roof. Lane changes and fresh steering begin beyond the portal.
    leg.cut=index+span
  elseif rolling then
    -- The initial horizon and a stalled station can need more than one
    -- copy of a phrase. Reflect alternate copies and their clearances.
    leg.revision=feed.revision
    leg.mirror=(previous.revision or 0)==feed.revision and not previous.mirror
    -- Keep only this profile for reversing. The same packet may be used
    -- twice at speed, so never overwrite its widths with a world's taper.
    local plan=plans[id]
    leg.strip={}
    local source=feed.latest and feed.latest[profile or 0] or heights[profile or 0]
    for i,frame in ipairs(source) do
      local r={unpack(frame)}
      if not feed.latest then
        for j=11,16 do r[j]=plan.rows[i][j] end
      end
      if leg.mirror then r[13],r[14],r[15],r[16]=r[14],r[13],r[16],r[15] end
      if plan.world=='city' then r[15],r[16]=0,0 end
      r[17]=plan.rows[i][17]
      leg.strip[i]=r
    end
  end
  if previous.tunnel then
    setLength(previous,index)
    legs[#legs].previous=previous
  end
end

local function preload(id)
  if plans[id] then return true end
  if not loading or loading.id~=id then loading=reader(id) end
  -- A typical four-minute song has about 10000 rows. At 128 per frame
  -- it is ready in the first few seconds without a long parsing frame.
  if read(loading,128) then
    materials(loading)
    plans[id],loading=loading,nil
    return true
  end
end

local function projected(seconds)
  -- Round the speed estimate to a section boundary. Keep at least 48 m
  -- of unchanged collision ahead for CSP to register the new surfaces.
  local travel=math.max(0,seconds)*math.abs(car.speedKmh)/3.6
  return span*math.max(math.ceil((cursor+span/2)/span),math.floor((cursor+travel/2)/span+.5))
end

local function radioChange()
  local state=rotation
  if not clock.active then state.position=nil; return false end
  local dt=math.max(0,clock.position-(state.position or clock.position))
  state.position=clock.position
  if state.data~=station.data then
    state.data=station.data
    local _,name,tags=state.data:match('^([^|]*)|([^|]*)|(.*)$')
    local fields={}
    for k,v in ((tags or '')..';'):gmatch("([%w_%-]+)='(.-)';") do
      if v~='' then fields[k:lower()]=v:lower():match('^%s*(.-)%s*$') end
    end
    local ad=fields.ad or fields.isad or fields.advertisement
    local title=fields.streamtitle
    -- Some stations send a literal break label in place of a track title.
    state.ad=ad=='1' or ad=='true' or ad=='yes' or title=='werbung' or title=='advertisement' or title=='ad break'
    if title=='' or title==(name or ''):lower() or title==station.station:lower() then title=nil end
    if not state.ad then
      if title and state.title and title~=state.title then state.pending=true end
      if title then state.title=title; state.age=0 end
      state.untitled=not title
    end
  end
  if state.ad then return false end
  -- The PCM clock stalls on a reconnect. Only count actual untitled
  -- playback, ignoring the static station ID sent as StreamTitle.
  if state.untitled then state.age=state.age+dt end
  return state.pending or state.age>=180
end

local function rotateRadio(leg)
  local state=rotation
  state.front=math.max(state.front,cursor)
  local change=radioChange()
  -- Never replace a visited road on the return trip, or an unfinished join.
  if cursor<state.front or state.join and cursor<state.join then return end
  if not state.target then state.target=(leg.id+math.random(1,worlds-1))%worlds end
  if not preload(state.target) or not change then return end
  -- Keep the current and next collision strips untouched. If a normal
  -- continuation already starts here, leave its first strip in place.
  local cut=(math.floor(cursor/span)+3)*span
  local previous,_,j=legAt(cut)
  if cut>previous.cut then
    previous=legs[j+1]
    if not previous then return end
    j=j+1
  end
  cut=math.max(cut,previous.first+span)
  while #legs>j do table.remove(legs) end
  clearAhead(cut)
  previous.cut,previous.pits,previous.tunnel=cut,true,cut+2.5*span
  local join=cut+3*span
  if (join-gridEnd)%(2*span)~=0 then join=join+span end
  local profile=((previous.profile or 0)+math.random(1,#heights))%(#heights+1)
  appendLeg(state.target,join,profile)
  legs[#legs].incoming=true
  state.target,state.join,state.pending,state.age=nil,join,false,0
end

local function sequence()
  local leg,plan,j=legAt(cursor)
  skyAt(leg,plan)
  local last=legs[#legs]
  if radio then
    if worlds then rotateRadio(leg); last=legs[#legs] end
    -- Live radio has no reliable end time. Continue even during a reconnect.
    -- Place the next origin on a zero of the broadcast arc and extend
    -- before the join enters the visible window, even at full speed.
    if cursor+17*span>=last.cut then
      local join=rolling and last.first>0 and last.cut or last.cut+span
      if (join-gridEnd)%(2*span)~=0 then join=join+span end
      appendLeg(last.id,join,last.profile)
    end
    return
  end
  if not clock.active then return end
  local song,nextID=clock.song,clock.upcoming
  local remaining=signal.remaining
  if transition and transition.song~=song then transition=nil end
  -- After a failed decoder or a very short song, recover using the
  -- recording actually playing. Never replace a section under the car.
  local behind=last.id~=song and not transition
  local target=behind and song or nextID
  local ready=preload(target)
  for id in pairs(plans) do
    if id~=0 and id~=target and id~=song and id~=last.id and id~=leg.id
        and not (legs[j-1] and legs[j-1].id==id) and not (legs[j+1] and legs[j+1].id==id) then
      plans[id]=nil
    end
  end
  if not transition and ready and (behind or remaining<=14 and target~=song) then
    -- First reserve the easy last ten seconds. Re-estimate speed closer
    -- to the change, once braking through the last bend is behind us.
    local cut=projected(behind and 0 or remaining-10)
    if last.first>cut and last~=leg then
      clearAhead(cut)
      while legs[#legs].first>cut do table.remove(legs) end
      last=legs[#legs]
    end
    cut=math.max(last.first+span,cut)
    last.cut=math.min(cut,last.cut)
    if not last.tunnel then
      last.pits=not behind and projected(remaining)>=last.cut+3*span
      last.tunnel=last.cut+(last.pits and 2.5*span or 0)
      -- A short song or decoder failure may be caught already on a
      -- straight. Leave the car's support untouched in that case.
      if last.cut>cursor+span/2-1 then clearAhead(last.cut) end
    end
    transition={song=song,limit=projected(remaining)/span}
    setLength(last,transition.limit*span)
  end
  if transition and not transition.joined and ready and (behind or remaining<=4) then
    local minimum=last.cut+(last.pits and 3 or 1)*span
    appendLeg(target,math.max(minimum,projected(behind and 0 or remaining)))
    legs[#legs].incoming=true
    transition.joined=true
    if behind then transition=nil end
  elseif not transition and cursor>=last.cut-span and remaining>14 then
    appendLeg(last.id,math.max(last.cut+span,projected(0)))
  end
end

local function reset()
  for i in pairs(pieces) do remove(i) end
  releasePending()
  confirming=nil
  cursor,energy=0,0
  resetLegs()
  meter.underwater=original.world=='ocean'
  meter.active=false
  field.active=false
  failed,starting=false,true
end
ac.onRelease(function()
  reset()
  if orbital then orbital.release() end
end)
ac.onSessionStart(reset)
ac.onCarJumped(0,function()
  if math.abs(car.position.x)<rows[1][5] and math.abs(car.position.z)<48 then reset() end
end)

-- Load the closest gap first, favouring the direction of a normal start.
-- Roughly 1.5 km of scenery on either layout. Keep the much smaller
-- collidable window independent of the distance a driver can see.
local offsets={1,0,-1,2,-2,3,-3,4,5}
for i=6,16 do offsets[#offsets+1]=i end
local function advance(dt)
  -- Never destroy or create visible meshes in an update that changes the
  -- physics scene. CSP also rebuilds bounding spheres for the visible meshes.
  rebuilding=false
  if cooldown>0 then
    cooldown=cooldown-1
    if cooldown>0 then return end
    retained={}
  end
  if #pendingRemoval>0 then
    releasePending()
    return
  end
  if confirming then
    -- A graphics frame doesn't guarantee a physics tick. One second
    -- without contact exhausts a 96 m section at highway racing speed.
    if physics.raycastTrack(confirming.origin,vec3(0,-1,0),6)<=0 then
      confirming.age=confirming.age+dt
      if confirming.age>1 then error('No contact on live section '..confirming.index..'. Check CSP Embree raycasting.') end
      return
    end
    confirming,starting=nil,false
  end
  -- Smooth over individual drum hits, in simulation time regardless of frame rate.
  local gain=1-math.exp(-dt/.7)
  energy=energy+((signal.active and signal.energy or 0)-energy)*gain
  meter.energy,meter.active=energy,signal.active
  -- Follow nearby samples in both directions. A global nearest-point search
  -- can jump to a later hairpin. One span covers far more than a frame of travel.
  local pos=car.position
  local best=math.huge
  local first=math.max(0,cursor-span)
  for j=first,cursor+span do
    local x,y,z=sample(j)
    local dist=(pos.x-x)^2+(pos.y-y)^2+(pos.z-z)^2
    if dist<best then best,cursor=dist,j end
  end
  updateField(cursor,pos)
  local plan=shuffle and select(2,legAt(cursor)) or original
  ice=plan.world=='ice'
  local at=cursor%steps
  local here=math.floor(cursor/steps)*count
  if shuffle then
    sequence()
    here=math.floor(cursor/span)
  elseif at>=gridEnd then
    here=here+math.ceil((at-gridEnd+1)*(count-1)/(steps-gridEnd))
  end
  -- Avoid filling the provisional straight with models and collision
  -- surfaces past the estimated song end. Two full sections still give
  -- CSP nearly two seconds of headroom at 350 km/h if the driver accelerates.
  local limit=math.huge
  if transition and not transition.joined then limit=math.max(here+3,transition.limit) end
  local wanted,solid,nextPiece={},{},nil
  for _,offset in ipairs(offsets) do
    local i=here+offset
    if i>=0 and i<limit then
      wanted[i]=true
      -- 48 intervals x 28 triangles x 3 sections bound the Embree rebuild
      -- to 4032 triangles even with runoff on both sides. Retain the full
      -- eight strips of banked road and the same visual horizon.
      if math.abs(offset)<=1 then solid[i]=true end
      if not pieces[i] and not nextPiece then nextPiece=i end
    end
  end
  if not rebuilding then
    -- One full section remains ahead when exchanging the trailing one.
    for i,piece in pairs(pieces) do
      if piece.road and not solid[i] then
        retire(piece)
        return
      end
    end
    for _,offset in ipairs(offsets) do
      local i=here+offset
      local piece=pieces[i]
      if solid[i] and piece and piece.collision and not piece.road then
        register(piece)
        return
      end
    end
  end
  for i in pairs(pieces) do if not wanted[i] then remove(i) end end
  if nextPiece then
    local piece={index=nextPiece,graphics={},queue={},floating={},rotors={},roofs={}}
    pieces[nextPiece]=piece
    local i=nextPiece%count
    local start=math.floor(nextPiece/count)*steps+boundary(i)
    local length=boundary(i+1)-boundary(i)
    piece.plan=original
    if shuffle then
      start,length=nextPiece*span,span
      piece.leg,piece.plan=legAt(start)
    end
    if nextPiece~=0 then build(piece,start,length) end
    edges(piece,start,length)
    decorate(piece,start,length)
  end
  -- Spread pooled KN5 instance creation over frames and keep road registration first.
  local budget=6
  for _,offset in ipairs(offsets) do
    local i=here+offset
    local piece=pieces[i]
    if piece then
      while #piece.queue>0 do
        local job=table.remove(piece.queue)
        -- A missing decoration must not interrupt collision registration for the road ahead.
        local ok,err=pcall(mount,piece,job[1],job[2])
        if not ok then
          local name=job[2][2]
          unavailable[modelPath(piece.plan,name)]=true
          ac.log('Skipped live '..name..': '..tostring(err))
        end
        budget=budget-1
        if budget==0 then return end
      end
    end
  end
end

function script.update(dt)
  if failed or sim.isReplayActive then return end
  if rolling then
    -- An unreadable revision (e.g. while the watcher exits) keeps the
    -- last complete road available for reconnects.
    if not pcall(pollRadio,dt) then feed.lines=nil end
  end
  local ok,err=pcall(advance,dt)
  if not ok then
    if starting then reset() end
    failed=true
    ac.log('Live road: '..tostring(err))
    ac.setMessage('Live road unavailable','Stop and check CSP track physics.',nil,30)
  end
end
