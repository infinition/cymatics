<p align="center">
  <img src="docs/cymatics.png" alt="Cymatics" width="200">
</p>

<h1 align="center">Cymatics</h1>

<p align="center">
  <strong>Direction artistique stylisee pour Blender: un shader de surface NPR, une chaine de compositing en quatorze etages, un ciel qui pose sa propre lumiere cle, et une camera reglee en termes de photographe.</strong>
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;·&nbsp; <a href="README.fr.md">Français</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence GPL-3.0-or-later" src="https://img.shields.io/badge/license-GPL--3.0--or--later-blue"></a>
  <img alt="Blender 5.0+" src="https://img.shields.io/badge/Blender-5.0%2B-orange">
  <a href="../../actions/workflows/ci.yml"><img alt="CI" src="../../actions/workflows/ci.yml/badge.svg"></a>
  <a href="../../releases/latest"><img alt="Derniere version" src="https://img.shields.io/github/v/release/infinition/cymatics?display_name=tag"></a>
</p>

---

Cymatics est un add-on Blender pour le concept art stylise. Il ne remplace
pas tes textures. Il remplace la facon dont la lumiere les lit, puis
reconstruit l'image par dessus.

Quatre etages, et c'est leur combinaison qui fait le rendu:

| Etage | Ce qu'il decide | Ou il agit |
| --- | --- | --- |
| Ciel | d'ou vient la lumiere, ce qu'il y a derriere le sujet | le monde, plus une lampe assortie |
| Shader de surface | comment la lumiere lit sur le volume | par materiau |
| Etalonnage image | a quoi ressemble l'image finie | le rendu entier |
| Camera | ce qui est dans le cadre, et ce qui y est net | la camera de la scene |

Interface en **francais et anglais**, changeable depuis l'en tete du
panneau. Blender 5.0 ou plus recent. Developpe et teste sous Blender 5.2 LTS.

---

## Ambiances

<p align="center">
  <img src="docs/look-raw.png" alt="Rendu EEVEE brut" width="420">
  <img src="docs/look-jade-dusk.png" alt="Ambiance Jade Dusk" width="420">
  <br>
  <em>A gauche le rendu brut. A droite la meme image avec l'ambiance Jade Dusk.</em>
</p>

<p align="center">
  <img src="docs/look-ink-wash.png" alt="Ambiance Ink Wash" width="420">
  <img src="docs/look-storm-iron.png" alt="Ambiance Storm Iron" width="420">
  <br>
  <em>Ink Wash, avec ligne de contour, aplats et toile. Storm Iron, avec
  brouillard, grain et halo en trainees.</em>
</p>

---

## Installation

Blender, Edit > Preferences > Get Extensions > Install from Disk, puis
choisir le zip depuis la [page des versions](../../releases/latest).

Depuis un clone, `python build.py` produit le meme zip dans `dist/`.

Panneau: vue 3D, barre laterale **N**, onglet **Cymatics**.

---

## Demarrer

1. Selectionner les objets.
2. Cliquer **Tout faire**, le gros bouton en haut du panneau.

Il enchaine: node group shader, ciel et sa lampe assortie, shader sur les
materiaux de la portee **en conservant leurs textures**, puis l'etage image.

Base Color, Normal, Roughness et Alpha sont rebranches tels quels. Le
Principled d'origine est conserve, seulement debranche de la sortie:
**Restaurer** le rebranche.

Deux reglages a faire ensuite, et rien d'autre n'est urgent:

- **Gain lumiere**, dans Mise en place. Le shader lit l'intensite reelle de
  tes lampes, qui n'a pas de borne haute. Environ 2 pour un soleil, environ
  9 pour des point lights faibles. Tout est plat et clair: baisser. Tout est
  dans l'ombre: monter.
- **Caler sur la scene**, dans Etalonnage image. Mesure la geometrie visible
  depuis la camera et en deduit la plage de brouillard et la plage de
  profondeur de la ligne. Sans ce calage la passe Mist sort a zero ou
  saturee, et le brouillard ne fait rien du tout.

---

## L'etage image, dans l'ordre

Quatorze etages, dans l'ordre ou l'image les traverse. C'est aussi l'ordre
des sous panneaux: ce qui se lit de haut en bas est ce que l'image subit.

| Etage | Ce qu'il fait |
| --- | --- |
| Entree | exposition, point noir, point blanc, gamma, balance des blancs |
| Filtre peinture | Kuwahara anisotrope, le coeur du rendu peint |
| Aplats | quantification de la valeur, cel shading sur l'image |
| Ligne de contour | silhouettes par la passe Depth, plis internes par la passe Normal |
| Atmosphere | perspective aerienne par la passe Mist |
| Flou de profondeur | flou masque par la distance au point de mise au point |
| Etalonnage couleur | ombres, mediums, hautes lumieres, plus lift, gain et gamma |
| Remap par rampe | la luminance choisit la couleur dans une rampe editable |
| Halo | bloom, halo de brume, trainees, fantomes, etoile |
| Optique | aberration chromatique et distorsion |
| Vignettage | teintable, forme reglable |
| Grain | animable |
| Toile | trame de papier en incrustation |
| Nettete | masque flou |

### Trois regles de construction

**Tout est toujours construit, meme eteint.** L'interrupteur d'un etage est
un facteur de melange entre l'image d'avant et l'image d'apres, pas une
reconstruction. Un etage a zero se rallume sans rien casser.

**Chaque reglage vit dans un noeud Value nomme**, regroupe dans un cadre par
etage en haut du groupe. Le panneau ecrit dedans: bouger un curseur change
l'image sans reconstruire le graphe.

**Chaque etape pose une sortie de diagnostic.** Le menu Voir l'etape envoie
n'importe quelle etape intermediaire vers la sortie du groupe, y compris les
masques: masque de ligne, facteur de brouillard, masques d'ombre et de haute
lumiere. C'est le chemin le plus court pour comprendre un reglage qui semble
ne rien faire.

### Solo et remise a zero

Chaque sous panneau porte deux boutons dans son en tete. Le **solo** eteint
tous les autres etages, comme sur une console de son: regler un etage a
l'aveugle au milieu de treize autres ne marche pas. Un second clic rallume
tout. La **remise a zero** ne touche que cet etage.

### Remap par rampe

<p align="center">
  <img src="docs/stage-ramp.png" alt="Remap par rampe" width="560">
  <br>
  <em>La luminance pilote une rampe de couleurs. Duotone, risographie,
  palette limitee.</em>
</p>

Six palettes de depart sont fournies, et la rampe elle meme s'edite
directement dans le panneau.

### Masques

<p align="center">
  <img src="docs/mask-background.png" alt="Brouillard et flou sur le fond seul" width="420">
  <img src="docs/mask-subject.png" alt="Brouillard et flou sur le sujet seul" width="420">
  <br>
  <em>Le meme brouillard et le meme flou, restreints au fond, puis au sujet.</em>
</p>

N'importe quel etage peut etre restreint a un sujet. Quatre sources de
masque coexistent dans le graphe, choisies par un index pour que la bascule
soit immediate: cryptomatte par nom d'objet, cryptomatte par nom de
materiau, index d'objet, index de materiau. Le masque s'inverse et son bord
se floute.

---

## Ciel et lumiere cle

<p align="center">
  <img src="docs/sky-ground-projection.png" alt="Ciel projete au sol" width="420">
  <img src="docs/sky-night.png" alt="Ciel de nuit avec lune et etoiles" width="420">
  <br>
  <em>A gauche un sol qui echantillonne le meme ciel, donc l'horizon se
  referme au lieu de laisser une couture. A droite la nuit, avec lune,
  etoiles et voie lactee.</em>
</p>

Le ciel vit dans un node group partage et non dans le monde, ce qui permet
de le lire ailleurs.

- **Fond**: degrade trois zones a hauteur d'horizon reglable, ou ciel
  physique de Blender
- **Soleil et lune**, chacun sa direction, un disque, un halo, et une phase
  pour la lune
- **Etoiles** posees par Voronoi avec eclat variable, fondu d'horizon, et
  une bande de voie lactee
- **Nuages** en bande de bruit fractal a hauteur reglable
- **Lampe assortie**: un soleil aligne sur le corps allume, cree et mis a
  jour avec le ciel

C'est ce dernier point qui relie le ciel au reste. Le shader de surface a
besoin d'une key dominante pour montrer quoi que ce soit: un ciel qui ne
pose pas sa lampe laisse le rendu plat, et c'est le shader qu'on accuse.

**Soleil depuis la vue** place la lumiere la ou tu regardes depuis. Tourne
la vue jusqu'a voir ce que tu veux eclairer, puis clique.

**Projeter au sol** echantillonne le ciel sur la geometrie selectionnee, en
prenant la direction du point de vue vers le point ombre. Sans selection, un
plan est cree.

---

## Modes moteur

Un mode moteur pose les quatre etages d'un coup, parce qu'aucun ne suffit
seul.

Le mode World of Warcraft suit l'equation publique du client:

```
light  = saturate(saturate(dot(-lightDir, N)) * diffuse + ambient)
color  = texture * light
result = mix(color, fogColor, fogFactor)
```

Trois consequences, et ce sont elles qui font le look:

- l'ambiante est **additive**, pas multiplicative, donc les ombres se posent
  sur un plancher colore et n'atteignent jamais le noir. C'est la premiere
  chose qui manque quand on essaie d'imiter le jeu.
- il n'y a **aucun speculaire** dans le pipeline des modeles. Tout brillant
  ajoute casse la ressemblance immediatement.
- le brouillard est **lineaire en distance** et va vers la couleur du ciel,
  ce qui referme le decor et sature l'horizon.

Le detail vient de la texture peinte a la main et non du shader, donc la
couche peinture est coupee dans ces modes.

Modes: `wow_ingame`, `wow_night`, `wow_cinematic`.

Sources: [wowdev.wiki/DB/Light](https://wowdev.wiki/DB/Light) et les
[notes de shading Wrath](https://github.com/wowserhq/wowser/wiki/Wrath-Shading)
du projet Wowser.

---

## Camera

Une focale et une ouverture disent plus qu'un champ de vision: 85 mm a f/2
est un portrait, 24 mm a f/8 est un plan large de decor. Les presets sont
ecrits dans ces termes et posent en une fois la focale, le capteur,
l'ouverture, la mise au point et le format de sortie.

`portrait_85`, `hero_50`, `story_35`, `environment_24`, `vista_18`,
`compression_135`, `cinema_40`, `game_third_person`, `isometric`.

**Cadrer la selection** deplace la camera et garde la focale. Reculer
plutot que zoomer, c'est ce qui garde la perspective, donc le plan.

Rien n'est stocke en double: les valeurs vivent sur la camera de Blender, la
ou Blender les attend. Le panneau les affiche directement.

---

## Le shader de surface

1. Le terme diffus passe par un `Shader to RGB`, normalise en Reinhard puis
   seuille. On obtient un masque lumiere / ombre controlable.
2. La zone eclairee est multipliee par `Light Tint`. La zone d'ombre est
   assombrie en courbe puis recoit teinte et saturation de `Shadow Tint` en
   mode COLOR. Un simple multiply neutraliserait la couleur, le mode COLOR
   la deplace en gardant la structure de valeurs de l'albedo.
3. Deux termes d'ambiance hemispheriques: `Sky Tint` sur les faces vers le
   haut, `Bounce Color` sur les faces vers le bas.
4. Rim par fresnel, speculaire seuille conditionne au masque de lumiere,
   assombrissement des creux, hachures d'ombre, variation procedurale de
   teinte et de valeur.
5. Emission ajoutee apres la somme, puis melange avec un shader transparent
   selon `Alpha`.

### Les reglages qui portent l'identite

`Light Gain` d'abord, voir plus haut. Ensuite `Light Balance` place le
terminator, et `Hue Split` dose l'ecart chromatique entre ombre et lumiere.
C'est ce dernier qui porte l'identite.

`Light Wrap` fait deborder la lumiere au dela du terminator geometrique sans
deplacer le seuil, ce qui adoucit un volume sans avoir a recaler
`Light Balance`.

`Rim Backlight` concentre le lisere du cote ombre. A zero il fait le tour
complet de la silhouette et se lit comme un detourage, a un il ne sort que
sur le contre jour.

### Effet peint a la main

`Paint Amount` dose l'ensemble. `Edge Wobble` deforme le bord ombre /
lumiere avec un bruit isotrope: c'est ce qui casse le terminator trop propre
du rendu 3D, et c'est le plus gros du gain. `Stroke Stretch` etire un second
bruit sur un axe pour poser une trame de valeur directionnelle sur les
aplats, lue comme une direction de brosse.

`Paint Scale` regle la taille des touches, et c'est le reglage a comprendre
en premier: **valeur haute = touches fines**. Le bruit est en espace objet,
donc la taille apparente depend de l'echelle du mesh. Sur une sphere de
rayon 1, scale 7 donne un bord peint lisible, scale 55 est invisible, scale
20 tourne au grain. Sur un objet dix fois plus grand, diviser le scale par
dix.

`Hatch Amount` pose des hachures dans les ombres, orientables par
`Hatch Angle`. Elles sont confinees au cote ombre du terminator: une hachure
qui deborde sur la lumiere se lit comme une texture de surface et non comme
un ombrage dessine.

### Limite a connaitre

Le shader est un systeme de reponse a la lumiere. Il lui faut une key
dominante pour montrer quoi que ce soit. Un rig fait de plusieurs point
lights de puissance voisine produit un remplissage omnidirectionnel: pas de
terminator, donc pas de split chaud / froid. Le shader ne peut pas inventer
une direction de lumiere qui n'existe pas dans la scene.

---

## Usage en script

```python
import bpy
from cymatics import camera, grade, shader, sky

shader.build_group()
shader.stylize_material(bpy.data.materials["Material"], "ember_forge", "metal")
shader.set_preset("ember_forge")             # repropage sur tout le fichier

sky.build_sky("golden_hour")
sky.set_sky("sun.intensity", 20.0)
sky.sync_sun_lamp()

grade.set_mist_range(9.0, 30.0)
grade.build_grade("ember_forge")
grade.set_control("outline.strength", 1.0)
grade.set_control("grade.saturation", 1.35)
grade.get_controls()                          # etat complet, par chemin
grade.set_output("CYM_Tap_paint")             # voir une etape
grade.set_output(None)                        # revenir a l'image finie

camera.apply_camera("cinema_40")
camera.frame_selection(margin=1.2)
```

Les chemins de reglage sont de la forme `etage.reglage`. La liste complete
est dans [`cymatics/params.py`](cymatics/params.py), ou dans le retour de
`get_controls()`.

---

## Organisation du code

```
cymatics/
    params.py       table declarative des reglages, source unique de verite
    shader.py       node group de surface, palettes, matieres, banc d'essai
    grade.py        construction du graphe de compositing
    sky.py          ciel, corps celestes, lampe assortie, projection au sol
    camera.py       mise en place de plan, en valeurs de photographe
    engines.py      modes qui imitent le rendu d'un moteur de jeu
    properties.py   proprietes de scene, fabriquees depuis la table
    operators.py    actions, calages automatiques, presets sur disque
    panels.py       interface, sous panneaux fabriques depuis la table
    i18n.py         locales et pont vers les traductions de Blender
    locales/        en.json, fr.json
```

`params.py` porte la table des reglages. Trois modules la lisent:
`grade.py` construit le graphe, `properties.py` fabrique les proprietes de
scene par introspection, `panels.py` dessine les curseurs dans l'ordre de la
table.

Ajouter un reglage, c'est donc une ligne dans la table plus son branchement
dans `grade.py`. Ni les proprietes, ni le panneau, ni le graphe ne peuvent
se desynchroniser, parce qu'aucun des trois n'a de liste a lui.

### Ecrire pour plusieurs versions de Blender

Le compositeur a change de noms de noeuds et de formes de sockets au fil
de la serie 5.x. Tout passe donc par des acces tolerants: `_new()` essaie plusieurs
types et renvoie None, `_seti()` ecrit dans un socket ou a defaut dans une
propriete, `_link()` renvoie False si le socket n'existe pas. Un noeud absent
laisse son etage passer l'image au lieu de faire echouer la construction
entiere.

Trois exemples concrets, tous rencontres sur 5.2: `CompositorNodeGamma` a
disparu au profit de `ShaderNodeGamma`, dont le socket s'appelle Color et non
Image. `CompositorNodeTexture` n'existe plus, le bruit vient maintenant de
`ShaderNodeTexNoise` pose en coordonnees image. Et le mode nettete du noeud
Filter a disparu, d'ou le masque flou construit a la main.

---

## Langues

Aucune chaine visible n'est ecrite en dur. Tout passe par `t(cle)`, resolue
depuis `locales/en.json` et `locales/fr.json`.

Deux chemins de traduction cohabitent, et c'est voulu. `t()` sert les
libelles dessines par l'addon et suit la langue choisie dans le panneau.
`bpy.app.translations` sert les infobulles, que Blender fige a
l'enregistrement des classes: le dictionnaire est construit depuis les memes
fichiers JSON, donc il n'y a qu'une source.

Ajouter une langue: deposer un `xx.json` dans `locales/`. Rien a changer
dans le code.

---

## Tests

```bash
blender --background --factory-startup --python tests/test_headless.py
blender --background --factory-startup --python tests/test_sky.py
blender --background --factory-startup --python tests/test_engine.py
blender --background --factory-startup --python tests/test_i18n.py
```

Chaque suite sort en code non nul des la premiere rupture, donc elles
servent aussi d'etapes de CI. La CI les passe sous Blender 5.0 et 5.2.

---

## Licence

GPL-3.0-or-later. Voir [LICENSE](LICENSE).
