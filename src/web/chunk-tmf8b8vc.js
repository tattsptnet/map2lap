import{U as n}from"./chunk-3p12he0p.js";import{cb as u}from"./chunk-nf4qy9kv.js";import{Id as s}from"./chunk-jwc5w4xp.js";var i=s(u(),1);function f(r,o,t,e="error"){n.post({id:r,title:o,message:t,tone:e,onDismiss:()=>n.remove(r)})}function m(r,o,t){i.useEffect(()=>{if(t)f(r,o,t);return()=>n.remove(r)},[r,o,t])}
export{f as a,m as b};
