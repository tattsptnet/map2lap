import {useEffect, useState} from "react";
import {get} from "../api";

type Cars = {cars: {id: string; name: string}[]; last: string | null};

/** Check the proposed car against the installed cars. An empty id means last driven. */
export function usePlayCar(initialCar?: string) {
  const [cars, setCars] = useState<Cars | null>(null);
  const [car, setCar] = useState("");
  const [loadError, setLoadError] = useState(false);
  useEffect(() => {
    let alive = true;
    Promise.all([get<Cars>("/api/cars"), get<{car: string | null}>("/api/settings")]).then(([available, settings]) => {
      if (!alive) return;
      if (!available || !Array.isArray(available.cars) || !settings) { setLoadError(true); return; }
      setCars(available);
      const preferred = initialCar ?? settings.car;
      setCar(available.cars.find(c => c.id === preferred)?.id ?? "");
    });
    return () => { alive = false; };
  }, [initialCar]);
  return {cars, car, setCar, loadError};
}

export function CarSelect({cars, car, setCar}: ReturnType<typeof usePlayCar>) {
  return <select aria-label="Car" value={car} disabled={!cars} onChange={e => setCar(e.target.value)}>
    <option value="">{cars?.last ? `Last driven (${cars.last})` : "Last driven"}</option>
    {cars?.cars.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
  </select>;
}
