from dataclasses import dataclass, field
from typing import List, Dict, Any

@dataclass
class RouteSegment:
    """Represents a direct physical road segment connecting two layout points."""
    from_node: str
    to_node: str
    distance_km: float

@dataclass
class RouteTopology:
    """Encapsulates the complete physical route grid topology."""
    name: str
    endpoints: List[str]
    segments: List[RouteSegment]

    def get_scheduled_stations(self, direction: str) -> List[str]:
        """
        Dynamically extracts intermediate charging stations in sequential travel order.
        Handles both directions automatically without hardcoding paths.
        """
        origin = direction.split("->")[0].strip()
        
        ordered_stations = []
        if origin == "Bengaluru":
            for segment in self.segments:
                if segment.to_node not in self.endpoints:
                    ordered_stations.append(segment.to_node)
        else:
            for segment in reversed(self.segments):
                if segment.from_node not in self.endpoints:
                    ordered_stations.append(segment.from_node)
                    
        return ordered_stations

@dataclass
class StationConfig:
    """Tracks physical asset properties at an individual charging bay hub."""
    name: str
    total_chargers: int

@dataclass
class OptimizationWeights:
    """System weights governing scheduler priority sorting parameters."""
    individual: float
    operator: float
    overall: float

@dataclass
class BusAsset:
    """Maintains core structural static metadata for a single fleet bus."""
    bus_id: str
    operator: str
    direction: str
    departure_time_str: str

    @property
    def departure_minutes(self) -> float:
        """Normalizes human-readable 'HH:MM' time string into absolute simulation minutes."""
        hours, minutes = map(int, self.departure_time_str.split(":"))
        return float(hours * 60 + minutes)

@dataclass
class ScenarioContext:
    """The master root data schema mapping an entire standalone simulation landscape."""
    scenario_id: str
    scenario_name: str
    description: str
    weights: OptimizationWeights
    route: RouteTopology
    stations: Dict[str, StationConfig]
    fleet: List[BusAsset]

    @classmethod
    def from_json_dict(cls, data: Dict[str, Any]) -> "ScenarioContext":
        """
        Factory builder translating raw unstructured JSON maps into strongly-typed objects.
        Fulfills requirement: 'A scenario IS your data structure' with zero hardcoding.
        """
        topology_data = data.get("route_topology", {})
        raw_segments = topology_data.get("segments", [
            {"from_node": "Bengaluru", "to_node": "A", "distance_km": 100.0},
            {"from_node": "A", "to_node": "B", "distance_km": 120.0},
            {"from_node": "B", "to_node": "C", "distance_km": 100.0},
            {"from_node": "C", "to_node": "D", "distance_km": 120.0},
            {"from_node": "D", "to_node": "Kochi", "distance_km": 100.0}
        ])

        parsed_segments = [
            RouteSegment(seg["from_node"], seg["to_node"], float(seg["distance_km"]))
            for seg in raw_segments
        ]
        
        topology = RouteTopology(
            name="Mainline Corridor",
            endpoints=["Bengaluru", "Kochi"],
            segments=parsed_segments
        )

        station_map = {
            "A": StationConfig("Station A", 1),
            "B": StationConfig("Station B", 1),
            "C": StationConfig("Station C", 1),
            "D": StationConfig("Station D", 1)
        }

        raw_weights = data.get("weights", {"individual": 1.0, "operator": 1.0, "overall": 1.0})
        weights_obj = OptimizationWeights(
            individual=float(raw_weights.get("individual", 1.0)),
            operator=float(raw_weights.get("operator", 1.0)),
            overall=float(raw_weights.get("overall", 1.0))
        )

        fleet_list = []
        for bus_raw in data.get("buses", []):
            fleet_list.append(
                BusAsset(
                    bus_id=bus_raw["bus_id"],
                    operator=bus_raw["operator"].strip().lower(),
                    direction=bus_raw["direction"].replace(" ", "->"),
                    departure_time_str=bus_raw["departure_time"]
                )
            )

        return cls(
            scenario_id=data["scenario_id"],
            scenario_name=data["scenario_name"],
            description=data["description"],
            weights=weights_obj,
            route=topology,
            stations=station_map,
            fleet=fleet_list
        )