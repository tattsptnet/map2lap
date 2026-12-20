import{ha as n}from"./chunk-3vfmhprg.js";import{ob as u}from"./chunk-wha823k3.js";import{$d as s}from"./chunk-0xtpe14y.js";var i=s(u(),1);function f(r,o,t,e="error"){n.post({id:r,title:o,message:t,tone:e,onDismiss:()=>n.remove(r)})}function m(r,o,t){i.useEffect(()=>{if(t)f(r,o,t);return()=>n.remove(r)},[r,o,t])}
export{f as a,m as b};
