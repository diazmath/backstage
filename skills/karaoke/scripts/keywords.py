"""Sung words -> small illustrated object (object names: video_objects.OBJETS). English, French, Spanish.
Only unambiguous words: an object that drops at the wrong moment can be funny, but not always.
Plain Python (used by prepare.py, studio.py and render.py)."""
import re
import unicodedata

_TABLE = {
    "diamant": "diamond diamonds diamant diamants ice cristal crystal jewel",
    "étoile": "star stars estrella estrellas etoile etoiles shine shining brille",
    "lune": "moon moonlight moonshine luna lune",
    "soleil": "sun sunshine sunlight sol soleil summer verano ete",
    "palmier": "playa beach palms palmera plage island isla",
    "cœur": "heart hearts love lover corazon amor amour coeur kiss kisses besos besitos bisous",
    "cœur brisé": "heartbreak broken goodbye adieu",
    "œil": "eye eyes ojos ojitos yeux oeil look see",
    "appareil photo": "foto fotos photo photos picture camera",
    "flamme": "fire fuego feu flammes flame burn burning hot caliente",
    "sablier": "tiempo time temps forever siempre toujours",
    "réveil": "tonight morning clock night-time minuit midnight",
    "boule disco": "party dancing dance dancefloor bailar baila perrear danse danser fete club",
    "fleur": "fleurs fleur flores flor flower flowers rose roses",
    "crâne": "dead muerte mort die",
    "sapin": "woods forest foret bosque tree trees",
    "boule d'énergie": "alien power energy energia",
    "bouclier": "bulletproof titanium shield strong armor",
    "planète": "universe world mundo monde planet earth tierra terre space",
    "éclair": "lightning thunder electric storm shock",
    "goutte": "rain tears cry crying pleurer larmes agua water lluvia pluie ocean sea mer",
    "note": "sing singing song songs chante chanter chanson canciones cancion music musique musica melody radio",
    "dodo": "sleep dream dreams dormir dors reve suenos",
    "étoile filante": "wish shooting",
    "trophée": "winner win champion victory gagner",
    "médaille": "gold golden oro",
    "drapeau d'arrivée": "finish race run running",
    "flocon": "cold snow ice-cold frio froid neige",
    "cloche": "bell bells ring",
    "piano": "piano keys",
    "point d'interrogation": "why porque pourquoi question",
    "vague": "waves wave surf",
    "montagne": "mountain mountains high higher montagne",
    "carte": "road highway map travel voyage camino",
    "chaussure": "shoes walk walking dancing-shoes",
}
MOTS = {m: objet for objet, mots in _TABLE.items() for m in mots.split()}


def normalise(mot: str) -> str:
    """"L'AMOUR," -> "amour"."""
    m = unicodedata.normalize("NFD", mot.lower().replace("œ", "oe"))
    m = "".join(ch for ch in m if unicodedata.category(ch) != "Mn")
    m = re.sub(r"^[a-z]{1,5}['’]", "", m)
    return re.sub(r"[^a-z0-9\-]", "", m)


def objet_du_mot(mot: str) -> str | None:
    return MOTS.get(normalise(mot))
