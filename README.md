# GRAB-ytb

Application de bureau pour Windows et Linux qui télécharge des vidéos et de la musique depuis
YouTube, YouTube Music et les autres sites pris en charge par
[yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Fonctions

- **Vidéo** : MP4, MKV ou WebM, dans toutes les définitions proposées par la source (jusqu'à 8K).
- **Audio** : MP3 (128 à 320 kbit/s), M4A, Opus, FLAC, WAV ou piste originale sans réencodage.
- **Playlists, chaînes et recherche**, avec sélection des éléments.
- Téléchargements parallèles, annulation, reprise là où le transfert s'était arrêté.
- Métadonnées, miniature, chapitres, sous-titres, retrait des segments sponsorisés.
- Mise à jour automatique de yt-dlp, sans réinstaller l'application.

## Installation

Les fichiers se trouvent dans la page **Releases** du dépôt.

**Windows 10/11** : lance `ytdownloader-windows-x64-setup.exe`. L'exécutable n'est pas signé, donc
SmartScreen affiche un avertissement : *Informations complémentaires > Exécuter quand même*.

**Linux x64** (glibc 2.39 ou plus : Ubuntu 24.04, Debian 13, Fedora 40…) :

```bash
tar xzf ytdownloader-linux-x64.tar.gz && ./install.sh
```

**Depuis les sources** (Python 3.11 ou plus, y compris Linux ARM64) :

```bash
pip install . && ytdownloader
```

Au premier lancement, l'application télécharge yt-dlp, ffmpeg et deno : environ 150 Mo, puis
500 Mo sur le disque. Un ffmpeg déjà installé sur le système est réutilisé.

## Choisir un format

YouTube ne diffuse que de l'audio compressé, en AAC ou en Opus. Convertir en FLAC, en WAV ou en
MP3 320 kbit/s produit un fichier plus lourd sans restaurer le moindre détail.

| Besoin | Choix |
| --- | --- |
| Lire une vidéo partout | MP4, 1080p ou moins |
| Garder la meilleure image | MKV, meilleure qualité |
| Écouter partout | MP3 |
| Garder le meilleur son | Original |

## Problèmes courants

| Message | Solution |
| --- | --- |
| YouTube limite ta connexion | Attendre, ou choisir un navigateur dans *Réglages > Cookies* |
| YouTube a refusé le flux | *Réglages > Mettre à jour les outils*, puis la version quotidienne |
| Cookies illisibles (Windows) | Utiliser Firefox : Chrome et Edge chiffrent leurs cookies |

Limites : les contenus sous DRM (films loués ou achetés) ne peuvent pas être téléchargés, et une
vidéo privée ou payante exige un compte qui y a accès.

## Développement

```bash
pip install -e .[dev]
pytest -n auto        # tests rapides, hors ligne
pytest -m network     # chaîne complète avec les vrais outils
ruff check . && ruff format .
```

| Dossier | Rôle |
| --- | --- |
| `src/ytdownloader/core` | Logique sans Qt : options, progression, erreurs, outils, réglages |
| `src/ytdownloader/ui` | Interface Qt, processus et file de téléchargements |
| `packaging` | PyInstaller, installateur Windows, script d'installation Linux |

Chaque téléchargement s'exécute dans son propre processus yt-dlp : l'interface reste fluide, une
annulation arrête aussi ffmpeg, et une panne n'affecte pas les autres téléchargements. Les outils
viennent de leurs releases GitHub officielles et sont contrôlés par SHA-256.

Publier une version : modifier `__version__` dans `src/ytdownloader/__init__.py`, puis pousser un
tag `vX.Y.Z` ou créer la release sur GitHub. GitHub Actions y ajoute les exécutables.

## Usage responsable

Les conditions d'utilisation de YouTube interdisent le téléchargement hors des fonctions prévues
par le service. Télécharge uniquement tes propres contenus, des contenus sous licence libre, ou
ceux pour lesquels tu disposes d'une autorisation ou d'une exception légale.
