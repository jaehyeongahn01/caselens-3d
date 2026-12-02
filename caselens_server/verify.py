"""Compare the viewer's post-command state with what the command asked for."""
MOD_ALIAS = {"t1ce": "t1ce", "t1c": "t1ce", "t1": "t1", "t1n": "t1", "t2": "t2", "t2w": "t2", "flair": "flair",
             "t2f": "flair", "t2_blade": "t2_blade", "t2_blade_cor": "t2_blade_cor"}


def _visible(state: dict, key: str):
    if key == "brain":
        return (state.get("brain") or {}).get("visible")
    if key == "head":
        return (state.get("head") or {}).get("visible")
    s = (state.get("structures") or {}).get(key)
    return None if s is None else s.get("visible")


def verify(name: str, args: dict, state: dict) -> list:
    out = []
    try:
        if name == "set_modality":
            q = args["modality"].lower()
            want = MOD_ALIAS.get(q, q)
            if state.get("modality") != want:
                out.append(f"modality is {state.get('modality')}, requested {want}")
        elif name in ("show_structure", "hide_structure"):
            want = name == "show_structure"
            if _visible(state, args["structure"]) is not want:
                out.append(f"structure {args['structure']} visible is {_visible(state, args['structure'])}, requested {want}")
        elif name == "set_brain_opacity":
            got = (state.get("brain") or {}).get("opacity")
            if got is None or abs(got - args["value"]) > 0.01:
                out.append(f"brain opacity is {got}, requested {args['value']}")
        elif name == "set_slice_position":
            cur = state.get("cursor") or {}
            if "vox" in args:
                if cur.get("vox") != list(args["vox"]):
                    out.append(f"cursor voxel is {cur.get('vox')}, requested {list(args['vox'])}")
            else:
                got = cur.get("mm") or []
                if len(got) != 3 or any(abs(g - w) > 1.0 for g, w in zip(got, args["mm"])):
                    out.append(f"cursor mm is {got}, requested {list(args['mm'])}")
        elif name == "set_camera_view":
            got = (state.get("camera") or {}).get("preset")
            if got != args["view"]:
                out.append(f"camera preset is {got}, requested {args['view']}")
        elif name == "highlight_segmentation":
            if state.get("highlight") != args["structure"]:
                out.append(f"highlight is {state.get('highlight')}, requested {args['structure']}")
        elif name == "reset_view":
            if state.get("highlight") is not None:
                out.append("highlight is still set after reset_view")
            if (state.get("camera") or {}).get("preset") != "home":
                out.append("camera preset is not home after reset_view")
    except (KeyError, TypeError, AttributeError) as e:
        out.append(f"state could not be checked: {type(e).__name__}")
    return out
