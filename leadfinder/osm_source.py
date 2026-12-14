"""Local OpenStreetMap extract discovery."""

import os
from pathlib import Path

import osmium


REGION_FILES = {
    "poznan": "wielkopolskie-latest.osm.pbf",
    "wroclaw": "dolnoslaskie-latest.osm.pbf",
    "warsaw": "mazowieckie-latest.osm.pbf",
}


class EstateAgentHandler(osmium.SimpleHandler):

    def __init__(self, bbox):
        super().__init__()
        self.bbox = bbox
        self.elements = []

    def inside(self, location):
        if not location.valid():
            return False

        south, west, north, east = self.bbox

        return (
            south <= location.lat <= north
            and west <= location.lon <= east
        )

    def collect(self, obj, object_type):
        tags = dict(obj.tags)

        if (
            tags.get("office") != "estate_agent"
            and tags.get("shop") != "estate_agent"
        ):
            return

        if not tags.get("name"):
            return

        self.elements.append({
            "type": object_type,
            "id": obj.id,
            "tags": tags,
        })

    def node(self, node):
        if self.inside(node.location):
            self.collect(node, "node")

    def way(self, way):
        if (
            way.tags.get("office") != "estate_agent"
            and way.tags.get("shop") != "estate_agent"
        ):
            return

        if any(self.inside(n.location) for n in way.nodes):
            self.collect(way, "way")


def discover_osm(city, bbox):
    data_dir = Path(os.getenv("OSM_DATA_DIR", "/app/osm-data"))
    path = data_dir / REGION_FILES[city]

    if not path.is_file():
        raise FileNotFoundError(f"Missing OSM extract: {path}")

    handler = EstateAgentHandler(bbox)
    handler.apply_file(str(path), locations=True)

    return handler.elements