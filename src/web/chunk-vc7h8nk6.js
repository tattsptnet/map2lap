async function e(t,r){try{return await(await fetch(t,{signal:r})).json()}catch{return null}}async function i(t,r){try{return await(await fetch(t,{method:"POST",headers:{"Content-Type":"application/json"},body:r===void 0?void 0:JSON.stringify(r)})).json()}catch(n){return{error:String(n)}}}
export{e as bb,i as cb};
