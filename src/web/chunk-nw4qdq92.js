import{U as n}from"./chunk-4h9wb52f.js";import{$a as u}from"./chunk-43pr78t5.js";import{Cd as s}from"./chunk-w05akwa9.js";var i=s(u(),1);function f(r,o,t,e="error"){n.post({id:r,title:o,message:t,tone:e,onDismiss:()=>n.remove(r)})}function m(r,o,t){i.useEffect(()=>{if(t)f(r,o,t);return()=>n.remove(r)},[r,o,t])}
export{f as a,m as b};
