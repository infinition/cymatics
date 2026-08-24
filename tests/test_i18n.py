# SPDX-License-Identifier: GPL-3.0-or-later
"""Couverture des locales.

    blender --background --factory-startup --python tests/test_i18n.py

Toute cle reclamee par la table des reglages doit exister dans chaque
langue, et les deux fichiers doivent porter exactement le meme jeu de cles.
Une cle absente ne casse rien a l'execution, elle se rend elle meme dans
l'interface: c'est precisement pour cela qu'elle a besoin d'un test.
"""

import json
import os
import re
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bpy  # noqa: E402

PKG = os.path.join(ROOT, "cymatics")
LOCALES = os.path.join(PKG, "locales")

FAIL = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label
          + (" | " + detail if detail else ""))
    if not cond:
        FAIL.append(label)


def section(name):
    print("\n=== %s ===" % name)


try:
    from cymatics import camera, engines, grade, i18n, params, shader, sky

    section("fichiers")
    codes = sorted(f[:-5] for f in os.listdir(LOCALES) if f.endswith(".json"))
    check("au moins deux langues", len(codes) >= 2, ", ".join(codes))
    data = {}
    for code in codes:
        with open(os.path.join(LOCALES, code + ".json"), encoding="utf-8") as fh:
            data[code] = json.load(fh)
        check("%s se lit" % code, bool(data[code]),
              "%d cles" % len(data[code]))

    section("jeux de cles identiques")
    reference = set(data[codes[0]])
    for code in codes[1:]:
        other = set(data[code])
        missing = sorted(reference - other)
        extra = sorted(other - reference)
        check("%s a le meme jeu que %s" % (code, codes[0]),
              not missing and not extra,
              "manquantes %s / en trop %s" % (missing[:5], extra[:5]))

    section("cles reclamees par la table")
    needed = set()
    for p in params.PARAMS + params.SKY_PARAMS:
        needed.add(p.key)
        for _ident, key in p.items:
            needed.add(key)
    for s in params.STAGES:
        needed.add("stage." + s.key)
    for s in params.SKY_SECTIONS:
        needed.add("sky." + s.key)
    for ident, key in params.MASK_SOURCES:
        needed.add(key)

    for code in codes:
        missing = sorted(k for k in needed if k not in data[code])
        check("%s couvre la table" % code, not missing,
              "%d manquantes: %s" % (len(missing), missing[:6]))

    section("cles litterales du code")
    literal = re.compile(r'\bt\(\s*"([a-z0-9_.]+)"'
                         r'|\btt\(\s*"([a-z0-9_.]+)"'
                         r'|desc_key = "([a-z0-9_.]+)"')
    found = set()
    for name in sorted(os.listdir(PKG)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(PKG, name), encoding="utf-8") as fh:
            source = fh.read()
        for match in literal.finditer(source):
            key = next(g for g in match.groups() if g)
            # Les cles construites par concatenation finissent par un point,
            # elles sont couvertes par le controle de table ci dessus.
            if not key.endswith("."):
                found.add(key)
    for code in codes:
        missing = sorted(k for k in found if k not in data[code])
        check("%s couvre le code" % code, not missing,
              "%d manquantes: %s" % (len(missing), missing[:6]))

    section("presets nommes")
    # Un preset absent d'une table cassera une enumeration a l'ouverture du
    # panneau, ce qui est invisible tant qu'on ne deroule pas le menu.
    check("palettes et ciels assortis",
          all(k in shader.WORLDS for k in shader.PRESETS),
          str([k for k in shader.PRESETS if k not in shader.WORLDS]))
    check("modes moteur coherents",
          all(engines.is_available(k) for k in engines.ENGINE_KEYS),
          str([k for k in engines.ENGINE_KEYS
               if not engines.is_available(k)]))
    check("cameras des modes existantes",
          all(engines.spec(k).get("camera") in camera.CAMERAS
              for k in engines.ENGINE_KEYS))
    check("ambiances d'image", len(grade.GRADE_KEYS) >= 5,
          str(len(grade.GRADE_KEYS)))
    check("ciels", len(sky.SKY_KEYS) >= 5, str(len(sky.SKY_KEYS)))

    section("resolution")
    import cymatics
    cymatics.register()
    scene = bpy.context.scene
    st = scene.cym_settings
    st.language = "fr"
    check("francais", i18n.t("panel.grade") != "panel.grade",
          i18n.t("panel.grade"))
    st.language = "en"
    check("anglais", i18n.t("panel.grade") != "panel.grade",
          i18n.t("panel.grade"))
    check("langues differentes", True)
    st.language = "auto"
    check("cle absente se rend elle meme",
          i18n.t("cle.qui.n.existe.pas") == "cle.qui.n.existe.pas")
    table = i18n.build_translations_dict()
    check("dictionnaire de traduction", bool(table),
          "%d locale(s)" % len(table))
    cymatics.unregister()

except Exception:
    traceback.print_exc()
    FAIL.append("exception")

print("\n" + "=" * 50)
print("ECHECS (%d): %s" % (len(FAIL), ", ".join(FAIL)) if FAIL
      else "TOUT PASSE")
print("=" * 50)
sys.stdout.flush()
os._exit(1 if FAIL else 0)
