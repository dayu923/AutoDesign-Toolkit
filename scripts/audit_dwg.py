"""Compare selected model-space fields directly in two DWGs using LibreDWG JSON."""

import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from autodesign.io import digest, dump, read, require, run


def inspect_dwg(path):
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "model.json"
        run(["dwgread", "-O", "JSON", "-o", out, path.resolve()])
        data = read(out)
        model = {}
        other = Counter()
        owners = {
            e["ownerhandle"][-1]: e["name"]
            for e in data["OBJECTS"]
            if e.get("entity") == "BLOCK" and e.get("name", "").startswith("*D")
        }
        dimensions = {}
        for e in data["OBJECTS"]:
            if "entity" not in e:
                continue
            if e.get("entmode") != 2 or e["entity"] in ("BLOCK", "ENDBLK"):
                other[e["entity"]] += 1
                owner = owners.get(e.get("ownerhandle", [None])[-1])
                if owner and e["entity"] not in ("BLOCK", "ENDBLK"):
                    dimensions[owner + "/" + format(e["handle"][-1], "X")] = e
                continue
            handle = f"{e['handle'][-1]:X}"
            require(handle not in model, "重复句柄")
            model[handle] = e
        return data["HEADER"]["INSUNITS"], model, other, dimensions


def normalized(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, list):
        return [normalized(x) for x in v]
    return v


def audit(src, dst):
    units, source, a, dims = inspect_dwg(src)
    units2, target, b, dims2 = inspect_dwg(dst)
    require(units == units2 and units != 0, "单位缺失或不一致")
    changes = {}
    fields = "entity ins_pt text text_height rect_width dim_rotation oblique_angle act_measurement def_pt xline1_pt xline2_pt start end radius center points scale rotation".split()
    for k, e in source.items():
        diff = [
            f
            for f in fields
            if normalized(e.get(f)) != normalized(target.get(k, {}).get(f))
        ]
        if diff:
            changes[k] = diff
    for k, e in dims.items():
        diff = [
            f
            for f in "entity start end corner1 corner2 corner3 corner4 x y z ins_pt text text_height attachment x_axis_dir".split()
            if normalized(e.get(f)) != normalized(dims2.get(k, {}).get(f))
        ]
        if diff:
            changes[k] = diff
    return dict(
        dimension_members=len(dims),
        reopened_members=len(dims2),
        source=digest(src),
        target=digest(dst),
        units=units,
        original=len(source),
        result=len(target),
        fields=fields,
        changes=changes,
        non_model_decrease=dict(a - b),
        dimensions={
            k: dict(rotation_rad=e["dim_rotation"], measurement=e["act_measurement"])
            for k, e in target.items()
            if e["entity"] == "DIMENSION_LINEAR"
        },
    )


if __name__ == "__main__":
    result = audit(*map(Path, sys.argv[1:]))
    print(dump(result))
    if result["changes"] or result["non_model_decrease"]:
        sys.exit(5)
