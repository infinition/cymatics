# -*- coding: utf-8 -*-
"""Chargement des locales et pont vers le systeme de traduction de Blender.

Regle du projet: aucune chaine visible n'est ecrite en dur dans le code.
Tout passe par t(cle), resolue depuis locales/<langue>.json.

Deux chemins de traduction cohabitent, et c'est voulu:

  - t(cle) sert les libelles dessines par l'addon (panneaux, boutons,
    rapports). Il suit la langue choisie dans le panneau, avec repli sur la
    locale Blender puis sur l'anglais.
  - bpy.app.translations sert les infobulles des proprietes, que Blender
    fige au moment de l'enregistrement de la classe. Le dictionnaire est
    construit depuis les memes fichiers JSON, donc il n'y a qu'une source.

Ajouter une langue: deposer locales/xx.json. Rien a changer dans le code.
"""

import json
import os

import bpy

_DIR = os.path.join(os.path.dirname(__file__), "locales")
_CACHE = {}
_FALLBACK = "en"

# Correspondance locale Blender vers fichier de langue. Le repli sur la
# partie avant le underscore couvre les variantes non listees (pt_BR, etc.).
_MAP = {
    "fr_FR": "fr",
    "fr": "fr",
    "en_US": "en",
    "en_GB": "en",
    "en": "en",
    "es_ES": "es",
    "es": "es",
    "de_DE": "de",
    "de": "de",
}

# Locales Blender a alimenter pour chaque fichier de langue, dans l'autre
# sens: sert a construire le dictionnaire bpy.app.translations.
_BLENDER_LOCALES = {
    "fr": ("fr_FR",),
    "en": ("en_US",),
    "es": ("es_ES",),
    "de": ("de_DE",),
}

_TRANSLATIONS_KEY = "cymatics"


def available():
    """Langues presentes dans locales/, triees."""
    if not os.path.isdir(_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(_DIR) if f.endswith(".json"))


def _load(lang):
    if lang in _CACHE:
        return _CACHE[lang]
    path = os.path.join(_DIR, lang + ".json")
    data = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
    _CACHE[lang] = data
    return data


def current_lang():
    """Langue active: choix du panneau, sinon locale Blender, sinon anglais."""
    scene = getattr(bpy.context, "scene", None)
    settings = getattr(scene, "cym_settings", None) if scene else None
    override = getattr(settings, "language", "auto") if settings else "auto"
    if override and override != "auto":
        return override
    loc = bpy.app.translations.locale
    if loc in _MAP:
        return _MAP[loc]
    return _MAP.get(loc.split("_")[0], _FALLBACK)


def t(key, **fmt):
    """Traduit une cle. Les {placeholders} sont remplis par fmt.

    Une cle absente se rend elle meme: un libelle brut dans l'interface
    signale immediatement une traduction manquante, ce qu'un texte vide ne
    ferait pas.
    """
    lang = current_lang()
    value = _load(lang).get(key)
    if value is None:
        value = _load(_FALLBACK).get(key, key)
    if fmt:
        try:
            value = value.format(**fmt)
        except (KeyError, IndexError):
            pass
    return value


def tt(key):
    """Libelle en anglais, pour les chaines figees a l'enregistrement.

    Les name et description des proprietes sont lus une seule fois par
    Blender. On les pose en anglais et on laisse bpy.app.translations faire
    le reste, sinon la langue resterait celle du chargement de l'addon.
    """
    return _load(_FALLBACK).get(key, key)


def build_translations_dict():
    """Dictionnaire au format bpy.app.translations.

    Forme attendue: {locale: {(contexte, source): traduction}}. La source
    est la chaine anglaise, c'est elle que Blender voit dans les proprietes.
    """
    out = {}
    en = _load(_FALLBACK)
    for lang in available():
        if lang == _FALLBACK:
            continue
        data = _load(lang)
        pairs = {}
        for key, src in en.items():
            target = data.get(key)
            if target and target != src:
                pairs[("*", src)] = target
        if not pairs:
            continue
        for locale in _BLENDER_LOCALES.get(lang, (lang,)):
            out[locale] = dict(pairs)
    return out


def register():
    clear_cache()
    try:
        bpy.app.translations.register(_TRANSLATIONS_KEY,
                                      build_translations_dict())
    except (ValueError, RuntimeError):
        # Deja enregistre par un rechargement precedent: sans importance.
        pass


def unregister():
    try:
        bpy.app.translations.unregister(_TRANSLATIONS_KEY)
    except (ValueError, RuntimeError):
        pass
    clear_cache()


def clear_cache():
    _CACHE.clear()
