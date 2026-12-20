import{Z as n}from"./chunk-zmpjdy6y.js";import{eb as u}from"./chunk-rmx08gs7.js";import{Pd as s}from"./chunk-eyzy8hcx.js";var i=s(u(),1);function f(r,o,t,e="error"){n.post({id:r,title:o,message:t,tone:e,onDismiss:()=>n.remove(r)})}function m(r,o,t){i.useEffect(()=>{if(t)f(r,o,t);return()=>n.remove(r)},[r,o,t])}
export{f as a,m as b};
