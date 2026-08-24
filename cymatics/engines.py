# -*- coding: utf-8 -*-
"""
CA Engines - modes qui imitent le rendu d'un moteur de jeu.

Un mode pose d'un coup les quatre etages du kit: palette de shader, type de
matiere, ambiance d'image et ciel. C'est ce qu'il faut pour retrouver un
rendu de moteur, parce qu'aucun des quatre ne suffit seul: la lumiere du
shader sans le brouillard de l'image ne donne rien, et l'inverse non plus.

Le mode World of Warcraft suit l'equation du client, qui est publique:

    light  = saturate(saturate(dot(-lightDir, N)) * diffuse + ambient)
    color  = texture * light
    result = mix(color, fogColor, fogFactor)

Trois consequences, et ce sont elles qui font le look:

  - l'ambiante est ADDITIVE, pas multiplicative. Les ombres ne descendent
    donc jamais vers le noir, elles se posent sur un plancher colore. C'est
    la premiere chose qui manque quand on essaie d'imiter le jeu.
  - il n'y a pas de speculaire dans le pipeline des modeles. Tout brillant
    ajoute casse la ressemblance immediatement.
  - le brouillard est lineaire en distance et va vers la couleur du ciel,
    ce qui referme le decor et sature l'horizon.

Le detail vient de la texture peinte a la main, pas du shader: la couche
peinture du kit est donc coupee dans ces modes, sans quoi on empile deux
langages de matiere.

Sources: wowdev.wiki/DB/Light et le resume de shading Wrath du projet
Wowser, listes dans le README.
"""

from . import grade, shader, sky

# Un mode nomme les quatre reglages. Les valeurs elles memes vivent dans
# les tables respectives: rien n'est duplique ici.
ENGINES = {
    "wow_ingame": {
        "palette": "wow_classic",
        "surface": "wow_prop",
        "look": "wow_ingame",
        "sky": "wow_day",
        "light_gain": 2.4,
        "camera": "game_third_person",
    },
    "wow_night": {
        "palette": "wow_night",
        "surface": "wow_prop",
        "look": "wow_ingame",
        "sky": "wow_night",
        "light_gain": 1.6,
        "camera": "game_third_person",
    },
    "wow_cinematic": {
        "palette": "wow_cinematic",
        "surface": "wow_character",
        "look": "wow_cinematic",
        "sky": "wow_day",
        "light_gain": 2.2,
        "camera": "hero_50",
    },
}

ENGINE_KEYS = tuple(ENGINES)


def spec(name):
    return ENGINES.get(name, {})


def is_available(name):
    """Verifie que les quatre presets nommes existent reellement."""
    data = ENGINES.get(name)
    if not data:
        return False
    return (data.get("palette") in shader.PRESETS
            and data.get("surface") in shader.SURFACES
            and data.get("look") in grade.GRADES
            and data.get("sky") in sky.SKIES)
