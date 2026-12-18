-- Exercise the single particle buffer, shelter and transfer between neighbouring radio designs.
local live=arg[2]=='live'
local gate={outside=true}
local function noop() end
local function vec(x,y,z) return {x=x or 0,y=y or 0,z=z or 0} end
vec3=vec
local sim={cameraPosition=vec(),cameraLook=vec(0,0,-1),cameraSide=vec(1,0,0),cameraUp=vec(0,1,0),cameraFOV=60,windowHeight=900}
local draws,uploads,roof=0,0,false
local root={createNode=function(self) return self end,createMesh=function(self) return self end,
  setVisible=noop,alterVertices=function(_,v)
    local shown=0
    for i=0,#v.raw,4 do
      if v.raw[i].pos.x~=v.raw[i+2].pos.x then shown=shown+1 end
    end
    assert(shown>100 and shown<5000)
    uploads=uploads+1
  end}
ac={getSim=function() return sim end,findNodes=function() return root end,connect=function() return gate end,
    StructItem={key=noop,boolean=noop},SharedNamespace={},IndicesBuffer=function() return {set=noop} end,
    VertexBuffer=function(n)
      local raw={}
      for i=0,n-1 do raw[i]={pos=vec(),normal=vec(),uv=vec()} end
      return {raw=raw}
    end}
mat4x4={identity=noop}
io.load=function() return live and 'radio' or nil end
io.relative=function(path) return path end
render={DepthMode={},BlendMode={},CullMode={},setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  mesh=function() draws=draws+1 end,createRay=function() return {physics=function() return roof and 10 or -1 end} end}
script={}
dofile(arg[1])
local function frames()
  for i=1,15 do script.frameBegin(.02,.02); script.draw3D() end
end
frames()
assert(draws==15 and uploads==15)
roof,gate.outside=true,false
frames()
assert(draws==15)
roof,gate.outside=false,true
frames()
assert(draws==30)
