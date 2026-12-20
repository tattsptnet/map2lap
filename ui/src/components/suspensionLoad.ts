type Support = {mass:number; stock:number; rate:number; packer?:number; stop?:number;
  stockPacker?:number; stockStop?:number; compression?:number; rebound?:number};

/** Apply the same spring correction as garagerates._multi to a donor damper. Pure. */
export function damperScale(selected:number, reference:number) {
  return reference > 0 && selected > 0 ? Math.sqrt(selected/reference) : 1;
}

/** Linear spring with a second parallel rate after packer engagement, N and mm. Pure. */
function compression(force:number, rate:number, packer?:number, stop?:number) {
  if (packer!=null && packer>=0 && stop && stop>0 && force>packer*rate)
    return packer+(force-packer*rate)/(rate+stop);
  return force/rate;
}

/** Compare static sag to stock and check one extra static load at each wheel. Pure. */
export function loadCase(row:Support, height:number) {
  if (!(row.mass>0 && row.stock>0 && row.rate>0)) return;
  // Half the dry sprung axle weight per side. This load case excludes
  // aero, damping, progression and transient weight transfer.
  const force = row.mass*9.81/2;
  const stock = compression(force,row.stock,row.stockPacker,row.stockStop);
  const rest = compression(force,row.rate,row.packer,row.stop);
  const loaded = compression(2*force,row.rate,row.packer,row.stop);
  const ceiling = (row.compression ?? Infinity)+height;
  const floor = (row.rebound ?? -Infinity)+height;
  const stockRest = Math.max(row.rebound ?? -Infinity,Math.min(row.compression ?? Infinity,stock));
  return {stockRest,rest:Math.max(floor,Math.min(ceiling,rest)),drop:rest-stock,bump:Math.max(0,Math.min(loaded,ceiling)-rest),
    limited:loaded>=ceiling,overextended:rest<=floor};
}
