"""Declarative per-object print hints for a 3MF plate. No hardware profile, tool or G-code."""

from xml.etree import ElementTree as ET

from defusedxml import ElementTree as safe_xml

BAMBU = "Metadata/model_settings.config"
PRUSA = "Metadata/Slic3r_PE_model.config"
RANGES = "Metadata/layer_config_ranges.xml"


def number(v):
    return format(float(v), ".10g")


def metadata(parts, nozzle, enabled):
    """Parts must be in the same order as the 3MF model resources and build."""
    if not enabled or not any(part.get("setup") for part in parts):
        return {}
    bbl = ET.Element("config")
    pe = ET.Element("config")
    layers = ET.Element("objects")
    for index, part in enumerate(parts, start=1):
        # Resource 1 is the color table. Layer ranges use one-based object order.
        oid = str(index + 1)
        key = part["id"]
        setup = part.get("setup")
        if not setup:
            continue
        walls, fill = str(setup["walls"]), number(setup["infill"]) + "%"
        bobj = ET.SubElement(bbl, "object", id=oid)
        pobj = ET.SubElement(pe, "object", id=oid)
        values = {"wall_loops": walls, "sparse_infill_density": fill}
        prusa_values = {"perimeters": walls, "fill_density": fill}
        if setup["infill"] == 100:
            values["sparse_infill_pattern"] = "zig-zag"
            prusa_values["fill_pattern"] = "rectilinear"
        for k, v in {"name": key, **values}.items():
            ET.SubElement(bobj, "metadata", key=k, value=v)
        for k, v in {"name": key, **prusa_values}.items():
            ET.SubElement(pobj, "metadata", type="object", key=k, value=v)
        mesh = ET.SubElement(bobj, "part", id=oid, subtype="normal_part")
        ET.SubElement(mesh, "metadata", key="name", value=key)
        vol = ET.SubElement(pobj, "volume", firstid="0", lastid=str(part["triangles"] - 1))
        ET.SubElement(vol, "metadata", type="volume", key="name", value=key)
        if 0.01 <= setup["layer"] <= 0.8 * nozzle:
            target = ET.SubElement(layers, "object", id=str(index))
            height = ET.SubElement(target, "range", min_z="0", max_z=number(part["stock"][2]))
            for k, v in {"extruder": "0", "layer_height": number(setup["layer"]), **values}.items():
                ET.SubElement(height, "option", opt_key=k).text = v
    return {
        name: ET.tostring(tree, encoding="utf-8", xml_declaration=True)
        for name, tree in ((BAMBU, bbl), (PRUSA, pe), (RANGES, layers))
        if len(tree)
    }


def content_types(configured):
    defaults = {
        "rels": "application/vnd.openxmlformats-package.relationships+xml",
        "model": "application/vnd.ms-package.3dmanufacturing-3dmodel+xml",
    }
    if configured:
        defaults.update(config="application/xml", xml="application/xml")
    table = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    for extension, value in defaults.items():
        ET.SubElement(table, "Default", Extension=extension, ContentType=value)
    return ET.tostring(table, encoding="utf-8", xml_declaration=True)


def verify_hints(archive, model, parts, nozzle, enabled, need):
    """Independently check settings against object IDs, build order and actual triangle ranges."""
    names = archive.namelist()
    objects = model.findall(".//{*}object")
    items = model.findall(".//{*}item")
    ids = [o.get("id") for o in objects]
    need(len(objects) == len(parts) and ids == [str(n + 2) for n in range(len(parts))], "3MF object IDs")
    need(ids == [item.get("objectid") for item in items], "3MF build order")
    present = [p for p in names if p.startswith("Metadata/")]
    need(len(set(names)) == len(names), "3MF duplicate entries")
    configured = [
        (j, o, p)
        for j, (o, p) in enumerate(zip(objects, parts, strict=True), 1)
        if enabled and p.get("setup")
    ]

    def parse(path):
        return safe_xml.fromstring(archive.read(path), forbid_dtd=True)

    if not configured:
        need(not present, "3MF geometry-only profile")
        return
    eligible = {str(j) for j, _, p in configured if 0.01 <= p["setup"]["layer"] <= 0.8 * nozzle}
    required = {BAMBU, PRUSA} | ({RANGES} if eligible else set())
    need(set(present) == required, "3MF settings files")
    types = {q.get("Extension"): q.get("ContentType") for q in parse("[Content_Types].xml")}
    need(types.get("xml") == types.get("config") == "application/xml", "3MF settings types")
    bbl, pe = parse(BAMBU), parse(PRUSA)
    layer_tree = parse(RANGES) if eligible else []
    ranges = {q.get("id"): q for q in layer_tree}
    need(len(bbl) == len(pe) == len(configured), "3MF configured objects")
    need(set(ranges) == eligible and len(layer_tree) == len(eligible), "3MF layer IDs")
    for b, s, (i, obj, p) in zip(bbl, pe, configured, strict=True):
        oid, key = obj.get("id"), p["id"]
        need(oid == b.get("id") == s.get("id") and key == obj.get("name"), "3MF settings mapping")
        need(b.find("part").get("id") == oid, "3MF part reference")
        vol = s.find("volume")
        count = len(obj.findall(".//{*}triangle"))
        need(
            vol.get("firstid") == "0"
            and int(vol.get("lastid")) == count - 1
            and count == p["triangles"],
            "3MF triangle range",
        )
        bvals, pvals = [{t.get("key"): t.get("value") for t in v.findall("metadata")} for v in (b, s)]
        setup = p["setup"]
        need(bvals["name"] == pvals["name"] == key, "3MF metadata name")
        need(str(setup["walls"]) == bvals["wall_loops"] == pvals["perimeters"], "3MF wall count")
        need(
            number(setup["infill"]) + "%" == bvals["sparse_infill_density"] == pvals["fill_density"],
            "3MF infill",
        )
        if setup["infill"] == 100:
            need(
                bvals["sparse_infill_pattern"] == "zig-zag" and pvals["fill_pattern"] == "rectilinear",
                "3MF solid infill",
            )
        if str(i) in eligible:
            region = ranges[str(i)].find("range")
            vals = {v.get("opt_key"): v.text for v in region}
            need(
                float(region.get("min_z")) == 0
                and abs(float(region.get("max_z")) - p["stock"][2]) < 1e-5,
                "3MF range height",
            )
            need(
                vals.get("layer_height") == number(setup["layer"])
                and vals.get("extruder") == "0"
                and all(vals.get(k) == v for k, v in bvals.items() if k != "name"),
                "3MF layer options",
            )
