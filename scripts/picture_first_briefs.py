"""Prepare an editable editorial queue and per-clip image prompts from locked media."""

import json


def create(work, title_lines=(), generate_art_briefs=False):
    work = work.resolve(strict=True)
    manifest = json.loads(
        (work / "picture_manifest.json").read_text(encoding="utf-8-sig")
    )
    clips = manifest["clips"]
    items = []
    prompts = []
    styles = (
        "embossed enamel letters",
        "layered paper lettering",
        "satin ribbons and metallic foil",
        "hand-painted outlined lettering",
        "dimensional porcelain type",
        "cut-paper filigree",
        "bold illustrated festival lettering",
    )
    palettes = (
        "emerald and champagne",
        "ruby and cream",
        "navy and pearl",
        "teal and warm copper",
        "plum and blush",
        "sapphire and silver",
        "amber and deep green",
        "coral and ultramarine",
    )
    for item in clips:
        n = item["clip"]
        name = f"clip_{n:03d}"
        script_path = work / "scripts" / f"{name}.json"
        script = (
            json.loads(script_path.read_text(encoding="utf-8-sig"))
            if script_path.exists()
            else {}
        )
        if script and script.get("picture_sha256") != item["picture_sha256"]:
            raise ValueError(f"{name}: script belongs to an older picture")
        items.append(
            {
                "clip": n,
                "picture": item["picture_path"],
                "picture_sha256": item["picture_sha256"],
                "sheet": str(work / "frames" / f"{name}.jpg"),
                "duration": item["duration"],
                "shots": [
                    {
                        "start": s["output_start_s"],
                        "end": s["output_end_s"],
                        "source": s["source"],
                    }
                    for s in item["shots"]
                ],
                "save_authored_script_to": str(script_path),
            }
        )
        if generate_art_briefs:
            lines = script.get("cover_title_lines") or list(title_lines)
            if not lines or any(not isinstance(x, str) or not x.strip() for x in lines):
                raise ValueError(f"{name}: set cover_title_lines or pass --title-line")
            style = script.get("cover_style") or (
                styles[(n - 1) % len(styles)]
                + ", "
                + palettes[((n - 1) // len(styles) + n - 1) % len(palettes)]
            )
            prompt = (
                "Make one original compact, wide Thai lettering badge for the top of a portrait video, "
                "with clear transparent alpha outside the silhouette. Draw and spell each supplied line "
                "exactly, including all tone marks: "
                + json.dumps(lines, ensure_ascii=False)
                + ". "
                "Use these art directions: " + style + ". "
                "Keep high contrast and strong edges at phone size. Exclude product images, people, "
                "watermarks and scene backgrounds. Keep a clean wide 3:1 silhouette."
            )
            prompts.append(
                {
                    "number": n,
                    "picture_sha256": item["picture_sha256"],
                    "lines": lines,
                    "art": style,
                    "prompt": prompt,
                }
            )

    def put(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        stage = path.with_suffix(".pending")
        stage.write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        stage.replace(path)

    put(work / "review_queue.json", items)
    if generate_art_briefs:
        dest = work / "cover_requests" / "badge_briefs.json"
        if (
            dest.exists()
            and json.loads(dest.read_text(encoding="utf-8-sig")) != prompts
        ):
            raise ValueError(
                f"An edited prompt manifest already exists. Preserve it or choose a fresh work directory: {dest}"
            )
        put(dest, prompts)
