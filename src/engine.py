import math
from typing import List, Dict, Any, Tuple
from src.models import ScenarioContext, BusAsset

class SimulationEngine:
    def __init__(self, context: ScenarioContext, speed_kmh: float = 60.0, max_range_km: float = 240.0, charge_time_mins: float = 25.0):
        self.ctx = context
        self.speed_kmh = speed_kmh
        self.max_range_km = max_range_km
        self.charge_time_mins = charge_time_mins
        self.transit_map = self._precalculate_transit_matrices()

    def _precalculate_transit_matrices(self) -> Dict[str, Dict[str, float]]:
        matrices = {"Bengaluru->Kochi": {}, "Kochi->Bengaluru": {}}
        cum_dist_fwd = 0.0
        for segment in self.ctx.route.segments:
            cum_dist_fwd += segment.distance_km
            if segment.to_node != "Kochi":
                matrices["Bengaluru->Kochi"][segment.to_node] = cum_dist_fwd

        cum_dist_bwd = 0.0
        for segment in reversed(self.ctx.route.segments):
            cum_dist_bwd += segment.distance_km
            if segment.from_node != "Bengaluru":
                matrices["Kochi->Bengaluru"][segment.from_node] = cum_dist_bwd
        return matrices

    def _determine_mandatory_stops(self, bus: BusAsset) -> List[str]:
        return self.ctx.route.get_scheduled_stations(bus.direction)

    def execute_schedule(self) -> Dict[str, Any]:
        charger_available_at = {s_name: 0.0 for s_name in self.ctx.stations}
        bus_timelines: Dict[str, List[Dict[str, Any]]] = {}
        station_ledgers: Dict[str, List[Dict[str, Any]]] = {s_name: [] for s_name in self.ctx.stations}
        
        operator_fleet_wait_times: Dict[str, float] = {}
        total_network_wait_minutes = 0.0

        active_buses = []
        for bus in self.ctx.fleet:
            operator_fleet_wait_times[bus.operator] = 0.0
            active_buses.append({
                "asset": bus,
                "current_time": bus.departure_minutes,
                "battery_remaining": self.max_range_km,
                "remaining_stops": self._determine_mandatory_stops(bus),
                "total_wait_time": 0.0,
                "last_stop": bus.direction.split("->")[0],
                "history": [{
                    "event": "Departed Origin Terminal",
                    "station": bus.direction.split("->")[0],
                    "time_normalized": bus.departure_minutes,
                    "time_str": bus.departure_time_str,
                    "battery_km": self.max_range_km,
                    "wait_minutes": 0.0
                }]
            })

        while any(len(b["remaining_stops"]) > 0 for b in active_buses):
            schedulable_buses = [b for b in active_buses if len(b["remaining_stops"]) > 0]
            
            arrival_events = []
            for b in schedulable_buses:
                next_station = b["remaining_stops"][0]
                if b["last_stop"] in ["Bengaluru", "Kochi"]:
                    leg_dist = self.transit_map[b["asset"].direction][next_station]
                else:
                    leg_dist = abs(self.transit_map[b["asset"].direction][next_station] - self.transit_map[b["asset"].direction][b["last_stop"]])
                
                travel_mins = (leg_dist / self.speed_kmh) * 60.0
                arrival_events.append((b["current_time"] + travel_mins, leg_dist, b))

            arrival_events.sort(key=lambda x: x[0])
            earliest_arrival, target_dist, chosen_bus = arrival_events[0]
            target_station = chosen_bus["remaining_stops"][0]

            contending_buses = []
            for arr_time, l_dist, b_ctx in arrival_events:
                if b_ctx["remaining_stops"][0] == target_station and arr_time <= max(earliest_arrival + 1.0, charger_available_at[target_station]):
                    contending_buses.append((arr_time, b_ctx, l_dist))

            def compute_priority_penalty(item) -> float:
                arr_time, b_ctx, _ = item
                charger_free = charger_available_at[target_station]
                potential_wait = max(0.0, charger_free - arr_time)
                
                w = self.ctx.weights
                individual_score = potential_wait * w.individual
                operator_score = operator_fleet_wait_times[b_ctx["asset"].operator] * w.operator
                network_score = total_network_wait_minutes * w.overall
                
                return -(individual_score + operator_score + network_score)

            contending_buses.sort(key=compute_priority_penalty)
            actual_arrival, bus_ctx, leg_distance = contending_buses[0]
            
            next_station = bus_ctx["remaining_stops"].pop(0)
            bus_ctx["battery_remaining"] -= leg_distance
            
            if bus_ctx["battery_remaining"] < 0:
                raise ValueError(f"CRITICAL FAULT: {bus_ctx['asset'].bus_id} depleted battery range completely before arriving at Station {next_station}!")

            charger_free_time = charger_available_at[next_station]
            start_charging = max(actual_arrival, charger_free_time)
            end_charging = start_charging + self.charge_time_mins
            actual_wait = start_charging - actual_arrival

            charger_available_at[next_station] = end_charging
            bus_ctx["total_wait_time"] += actual_wait
            operator_fleet_wait_times[bus_ctx["asset"].operator] += actual_wait
            total_network_wait_minutes += actual_wait

            bus_ctx["history"].append({
                "event": f"Arrived at Station {next_station}",
                "station": next_station,
                "time_normalized": actual_arrival,
                "time_str": f"{int(actual_arrival//60):02d}:{int(actual_arrival%60):02d}",
                "battery_km": bus_ctx["battery_remaining"],
                "wait_minutes": actual_wait
            })
            
            bus_ctx["battery_remaining"] = self.max_range_km
            bus_ctx["current_time"] = end_charging
            bus_ctx["last_stop"] = next_station

            bus_ctx["history"].append({
                "event": f"Completed Charge at Station {next_station}",
                "station": next_station,
                "time_normalized": end_charging,
                "time_str": f"{int(end_charging//60):02d}:{int(end_charging%60):02d}",
                "battery_km": self.max_range_km,
                "wait_minutes": 0.0
            })

            station_ledgers[next_station].append({
                "Bus ID": bus_ctx["asset"].bus_id,
                "Operator": bus_ctx["asset"].operator.upper(),
                "Arrival Time": f"{int(actual_arrival//60):02d}:{int(actual_arrival%60):02d}",
                "Start Charging": f"{int(start_charging//60):02d}:{int(start_charging%60):02d}",
                "End Charging": f"{int(end_charging//60):02d}:{int(end_charging%60):02d}",
                "Queue Wait (mins)": round(actual_wait, 1)
            })

        for bus_ctx in active_buses:
            dest = bus_ctx["asset"].direction.split("->")[1]
            last_station = bus_ctx["last_stop"]
            dist_to_destination = 540.0 - self.transit_map[bus_ctx["asset"].direction][last_station]
            
            travel_time_mins = (dist_to_destination / self.speed_kmh) * 60.0
            final_arrival_time = bus_ctx["current_time"] + travel_time_mins
            bus_ctx["battery_remaining"] -= dist_to_destination
            
            bus_ctx["history"].append({
                "event": "Arrived at Destination Terminal",
                "station": dest,
                "time_normalized": final_arrival_time,
                "time_str": f"{int(final_arrival_time//60):02d}:{int(final_arrival_time%60):02d}",
                "battery_km": bus_ctx["battery_remaining"],
                "wait_minutes": 0.0
            })
            bus_timelines[bus_ctx["asset"].bus_id] = bus_ctx["history"]

        return {"bus_timelines": bus_timelines, "station_ledgers": station_ledgers}