"""Read-only CSS literal-color budget; does not modify gate configuration."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = 60
NAMED = set("""aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgrey darkgreen darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray grey green greenyellow honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgrey lightgreen lightpink lightsalmon lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen""".split())
COLOR = re.compile(r"#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^)]*\)|\b(?:"+"|".join(sorted(NAMED))+r")\b", re.I)
IGNORE = re.compile(r"/\*.*?\*/|url\([^)]*\)|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", re.S | re.I)
DECLARATION = re.compile(r"(?:^|[;{])\s*([\w-]+)\s*:\s*([^;{}]+)")

def inspect_css(text, name):
    # Keep line positions while excluding comments, strings and URL fragments.
    clean = IGNORE.sub(lambda m: "".join("\n" if c == "\n" else " " for c in m[0]), text)
    rows = []
    for declaration in DECLARATION.finditer(clean):
        prop = declaration[1]
        for color in COLOR.finditer(declaration[2]):
            offset = declaration.start(2) + color.start()
            rows.append(dict(file=name, line=clean.count("\n", 0, offset)+1,
                             property=prop, color=color[0],
                             kind="token" if prop.startswith("--") else "page"))
    return rows

def inspect_tree(directory):
    return [row for path in sorted(directory.rglob("*.css"))
            for row in inspect_css(path.read_text(encoding="utf-8"), path.relative_to(directory).as_posix())]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT/"medical_admin/static")
    parser.add_argument("--json", type=Path, help="Optional evidence output; use tools/.cache/phase0")
    args = parser.parse_args()
    rows = inspect_tree(args.directory)
    counts = {}
    for row in rows:
        item = counts.setdefault(row["file"], dict(page=0, token=0))
        item[row["kind"]] += 1
    total = sum(item["page"] for item in counts.values())
    result = dict(baseline=BASELINE, page=total, files=counts, allowed=total <= BASELINE, occurrences=rows)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "occurrences"}, ensure_ascii=False))
    return 0 if result["allowed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
