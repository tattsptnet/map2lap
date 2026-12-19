import{T as n}from"./chunk-mnwf2n1w.js";import{cb as u}from"./chunk-kkajrbsa.js";import{Nd as s}from"./chunk-tzemwn2k.js";var i=s(u(),1);function f(r,o,t,e="error"){n.post({id:r,title:o,message:t,tone:e,onDismiss:()=>n.remove(r)})}function m(r,o,t){i.useEffect(()=>{if(t)f(r,o,t);return()=>n.remove(r)},[r,o,t])}
export{f as a,m as b};
