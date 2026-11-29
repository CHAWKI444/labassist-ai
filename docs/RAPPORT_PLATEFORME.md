# Rapport de la plateforme LabAssist AI

Document de prise en main : ce qu’est la plateforme, les fichiers indispensables, les commandes, et comment la lancer en un double-clic.

LabAssist AI est une application web **locale** pour un laboratoire d’analyses (données fictives uniquement). Elle combine un assistant documentaire et deux modules d’analyse de données. Aucun dossier patient réel ne doit y être chargé. L’assistant ne pose pas de diagnostic.

---

## 1. Ce que fait la plateforme

| Module | Rôle | Qui y accède |
|--------|------|----------------|
| **Assistant** | Répond aux questions à partir des documents, des connaissances validées et de la mémoire de l’utilisateur | Tous les comptes connectés |
| **LabVision AI** | Contrôle la qualité d’un fichier CSV/Excel et signale les valeurs inhabituelles | Personnel et administrateur |
| **Big Data** | Traite des fichiers plus volumineux (Pandas, et Spark si Java est installé) | Personnel et administrateur |
| **Administration** | Utilisateurs, invitations, métriques de l’IA | Administrateur (invitations aussi pour le personnel) |

L’assistant coordonne trois sources :

| Nom | Signification | D’où vient la réponse |
|-----|----------------|------------------------|
| **RAG** | Recherche dans les documents importés (PDF, TXT, DOCX) | Index FAISS + embeddings `bge-m3` |
| **CAG** | Connaissances déjà approuvées (FAQ, procédures, politiques) | Base PostgreSQL, préparée à l’avance |
| **MAG** | Préférences de l’utilisateur (opt-in) | Mémoire personnelle, sans donnée de santé |

Le modèle de langage tourne **sur la machine**, via Ollama (`mistral` par défaut). Les textes des questions ne sont pas envoyés à un service cloud.

Cinq modes de réponse dans le chat : **Auto**, **RAG**, **CAG**, **MAG**, **Hybride**.

---

## 2. Architecture

```text
Navigateur  http://localhost:5173
    |
    |  pages React (Vite). Les appels /api sont renvoyés vers le backend.
    v
Frontend React + TypeScript          port 5173
    |
    |  HTTP JSON et flux SSE (réponses du chat en direct)
    v
Backend FastAPI                      port 8000
    |-- PostgreSQL                    port 5432   (comptes, documents, connaissances, résultats)
    |-- Ollama                        port 11434  (chat mistral + embeddings bge-m3)
    |-- FAISS                         fichiers locaux (vecteurs des documents)
    |-- LabVision                     Pandas, scikit-learn (en mémoire, durée limitée)
    `-- Big Data                      Pandas, Parquet ; Spark et Kafka seulement s'ils sont installés
```

Deux processus doivent tourner en même temps : le backend et le frontend. PostgreSQL et Ollama doivent déjà être démarrés (Ollama est nécessaire pour le chat et l’indexation, pas pour ouvrir l’écran de connexion).

---

## 3. Pages de l’interface

| Adresse | Page | Rôle minimum |
|---------|------|----------------|
| `/login`, `/register` | Connexion, inscription (rôle patient si l’inscription libre est activée) | public |
| `/invite` | Acceptation d’une invitation | public (lien reçu) |
| `/chat` | Assistant | connecté |
| `/dashboard` | Tableau de bord d’activité | connecté |
| `/history` | Historique des conversations | connecté |
| `/memory` | Mémoire personnelle (MAG) | connecté |
| `/notifications` | Notifications | connecté |
| `/settings` | Paramètres du compte | connecté |
| `/staff/documents` | Import et indexation des documents | personnel, admin |
| `/staff/knowledge` | Base de connaissances (brouillon, approbation) | personnel, admin |
| `/labvision` | Qualité des données et anomalies | personnel, admin |
| `/bigdata` | Jobs, streaming, historique Big Data | personnel, admin |
| `/invitations` | Invitations par e-mail | personnel, admin |
| `/admin` | Performance de l’IA | admin |
| `/admin/users` | Gestion des utilisateurs | admin |

---

## 4. Fichiers indispensables

Tout se passe dans le dossier `labassist-ai`.

| Fichier ou dossier | Obligatoire | Rôle |
|--------------------|-------------|------|
| `.env` | oui | Secrets et réglages. Copié depuis `.env.example`. **Jamais versionné.** |
| `.env.example` | modèle | Liste commentée de toutes les variables |
| `lancer.bat` | pour le double-clic | Démarre le projet |
| `lancer.ps1` | appelé par le `.bat` | Vérifie, installe si besoin, lance les deux serveurs |
| `backend\requirements.txt` | oui | Dépendances Python de l’application |
| `backend\requirements-dev.txt` | oui | Les mêmes + pytest |
| `backend\requirements-bigdata.txt` | non | PySpark, Kafka, Parquet (optionnel) |
| `backend\requirements-st.txt` | non | Embeddings dans Python au lieu d’Ollama |
| `backend\.venv\` | créé à l’installation | Python isolé du projet. Le backend doit toujours utiliser cet interpréteur |
| `backend\alembic\` | oui | Migrations des tables PostgreSQL |
| `backend\app\main.py` | oui | Point d’entrée FastAPI |
| `backend\app\scripts\seed.py` | première fois | Crée l’administrateur et les comptes de démonstration |
| `frontend\package.json` | oui | Dépendances et scripts npm |
| `frontend\node_modules\` | créé par `npm install` | Librairies JavaScript |
| `frontend\.env.example` | non en local | Utile seulement si le frontend n’est pas servi par Vite sur le même poste |
| `docs\sample-documents\` | pour la démo RAG | Deux textes fictifs à indexer |
| `docs\sample-datasets\` | pour LabVision / Big Data | CSV d’exemple |

Fichiers produits au fil de l’eau (ne pas les partager s’ils contiennent des essais) :

| Dossier | Contenu |
|---------|---------|
| `backend\data\` | Index, brouillons, boîte d’e-mails de développement (`.eml`), fichiers Big Data |
| `frontend\dist\` | Build de production (`npm run build`) |

### Variables à remplir dans `.env` avant le premier lancement

Générer la clé :

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

| Variable | Exemple de forme | Pourquoi |
|----------|------------------|----------|
| `SECRET_KEY` | chaîne d’au moins 32 caractères | Signature des sessions. Le backend refuse de démarrer sans elle |
| `DATABASE_URL` | `postgresql+psycopg2://labassist:MOT@localhost:5432/labassist` | Connexion PostgreSQL |
| `ADMIN_EMAIL` | `admin@labassist.local` | Compte créé par le script d’amorçage |
| `ADMIN_PASSWORD` | mot de passe choisi par vous | Mot de passe de cet administrateur |
| `DEMO_USER_PASSWORD` | mot de passe choisi par vous | Mot de passe de `staff@labassist.local` et `patient@labassist.local` |

Le reste de `.env.example` a déjà des valeurs par défaut (modèle `mistral`, port Ollama `11434`, limites LabVision, Big Data activé, e-mails enregistrés en fichiers locaux plutôt qu’envoyés).

---

## 5. Prérequis (Windows)

| Outil | Version | Vérification |
|-------|---------|----------------|
| Python | 3.11 ou plus | `py -3.11 --version` |
| Node.js | 20 ou plus | `node --version` |
| PostgreSQL | 14 ou plus | `psql --version` |
| Ollama | récent | `ollama --version` |

Mémoire conseillée : **16 Go**. Le modèle `mistral` occupe environ 4,5 Go. Sur une machine plus petite, mettre `OLLAMA_MODEL=phi3:mini` dans `.env` après `ollama pull phi3:mini`.

---

## 6. Installation la première fois

Les commandes PowerShell partent du dossier `labassist-ai`, sauf quand une ligne `cd` dit le contraire.

### 6.1 PostgreSQL

1. Installer PostgreSQL (port `5432`) et noter le mot de passe de l’utilisateur `postgres`.
2. Si `psql` n’est pas reconnu :

```powershell
$env:Path += ";C:\Program Files\PostgreSQL\16\bin"
```

(adapter `16` à la version installée).

3. Créer le rôle et la base. Remplacer le mot de passe par le vôtre, le même que dans `DATABASE_URL` :

```powershell
psql -U postgres -c "CREATE ROLE labassist WITH LOGIN PASSWORD 'choisir-un-mot-de-passe-fort';"
psql -U postgres -c "CREATE DATABASE labassist OWNER labassist ENCODING 'UTF8';"
```

### 6.2 Ollama

```powershell
ollama serve
ollama pull mistral
ollama pull bge-m3
ollama list
```

`ollama serve` est inutile si l’icône Ollama est déjà dans la barre des tâches. Les deux modèles doivent apparaître dans `ollama list`.

### 6.3 Configuration

```powershell
cd C:\Users\chawk\labassit\labassist-ai
Copy-Item .env.example .env
notepad .env
```

Renseigner au minimum les cinq variables du tableau de la section 4.

### 6.4 Suite : soit le lanceur, soit les commandes manuelles

Le fichier `lancer.bat` fait les étapes 6.5 et 6.6 (environnement Python, `npm install`, migrations) s’il les trouve absentes, puis démarre les deux serveurs.

La création des comptes de démonstration reste une commande à part (section 7), pour ne pas la rejouer à chaque ouverture.

---

## 7. Lancer le projet

### Méthode recommandée : un seul fichier

Dans l’explorateur de fichiers, ouvrir le dossier `labassist-ai` et **double-cliquer sur `lancer.bat`**.

Ce fichier appelle `lancer.ps1`, qui :

1. vérifie Python 3.11+, Node.js et la présence de `.env` ;
2. crée `backend\.venv` et installe `requirements-dev.txt` si besoin ;
3. lance `npm install` dans `frontend` si `node_modules` est absent ;
4. applique les migrations (`alembic upgrade head`) ;
5. ouvre une fenêtre **LabAssist - Backend** (API, port 8000) ;
6. ouvre une fenêtre **LabAssist - Frontend** (interface, port 5173) ;
7. ouvre le navigateur sur `http://localhost:5173`.

Équivalent dans PowerShell :

```powershell
cd C:\Users\chawk\labassit\labassist-ai
.\lancer.bat
```

Première création des comptes fictifs (une fois `.env` rempli, PostgreSQL démarré) :

```powershell
.\lancer.ps1 -PremiereFois
```

Cette option exécute `seed --demo` (administrateur, personnel, patient, connaissances approuvées) et, si Ollama répond, indexe les documents de `docs\sample-documents`.

**Laisser les deux fenêtres ouvertes.** Les fermer, ou y appuyer sur Ctrl+C, arrête le service correspondant. Si les ports 8000 ou 5173 sont déjà pris, le script ne lance pas une deuxième copie.

### Méthode manuelle (deux terminaux)

Terminal 1 — API :

```powershell
cd C:\Users\chawk\labassit\labassist-ai\backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app.scripts.seed --demo
python -m app.scripts.seed --sample-docs
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

`Activate.ps1` n’est utile que dans un terminal interactif. Si PowerShell bloque le script :

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Les trois lignes `venv`, `pip` et `seed` ne sont pas à refaire à chaque démarrage. Au quotidien, après activation :

```powershell
cd C:\Users\chawk\labassit\labassist-ai\backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — interface :

```powershell
cd C:\Users\chawk\labassit\labassist-ai\frontend
npm install
npm run dev
```

`npm install` seulement la première fois (ou après un changement de `package.json`). Ensuite, `npm run dev` suffit.

Toujours lancer l’API avec `backend\.venv\Scripts\python.exe`. Le Python du système n’a pas Pandas, scikit-learn ni ReportLab : LabVision renverrait alors une erreur.

---

## 8. Vérifier que tout répond

| Contrôle | Adresse ou commande | Résultat attendu |
|----------|---------------------|------------------|
| Interface | http://localhost:5173 | Page de connexion |
| Santé | http://127.0.0.1:8000/api/health | `database.ok` vrai et `ollama.reachable` vrai |
| API interactive | http://127.0.0.1:8000/docs | Liste des routes FastAPI |

Comptes créés par `seed --demo` (fictifs) :

| E-mail | Rôle | Mot de passe |
|--------|------|----------------|
| valeur de `ADMIN_EMAIL` | administrateur | valeur de `ADMIN_PASSWORD` |
| `staff@labassist.local` | personnel | valeur de `DEMO_USER_PASSWORD` |
| `patient@labassist.local` | patient | valeur de `DEMO_USER_PASSWORD` |

Le patient voit le chat et sa mémoire, sur les documents publics seulement. Le personnel ajoute les documents, les connaissances en brouillon, LabVision et Big Data. L’administrateur approuve les connaissances et gère les utilisateurs.

Vite envoie tout ce qui commence par `/api` vers `http://127.0.0.1:8000` (`frontend\vite.config.ts`, variable optionnelle `VITE_BACKEND_URL`).

---

## 9. API (préfixe `/api`)

| Préfixe | Domaine |
|---------|---------|
| `/api/health` | État base de données et Ollama |
| `/api/auth` | Connexion, inscription, session |
| `/api/chat` | Questions, réponse en flux |
| `/api/conversations` | Historique |
| `/api/documents` | Documents RAG |
| `/api/knowledge` | Connaissances CAG |
| `/api/memories` | Mémoire MAG |
| `/api/notifications` | Notifications |
| `/api/invitations` | Invitations |
| `/api/dashboard` | Indicateurs |
| `/api/admin` | Métriques IA |
| `/api/admin/users` | Utilisateurs |
| `/api/labvision` | Qualité et anomalies |
| `/api/bigdata` | Jobs Big Data et streaming |

Le détail de chaque route est dans http://127.0.0.1:8000/docs une fois le backend démarré.

---

## 10. Big Data (optionnel)

Le module démarre sans Spark ni Kafka. Sans Java, les gros fichiers restent traités par Pandas, avec un plafond de lignes et un avertissement.

Pour activer Spark :

```powershell
cd C:\Users\chawk\labassit\labassist-ai\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-bigdata.txt
```

Il faut un JDK 17 et la variable `JAVA_HOME`. Le guide pas à pas est dans `docs\BIG_DATA_SETUP.md`. Jeux d’essai :

```powershell
python -m app.scripts.generate_bigdata_sample
```

Cela écrit `docs\sample-datasets\bigdata-small.csv` (500 lignes, Pandas) et `bigdata-large.csv` (60 000 lignes, Spark si disponible).

---

## 11. Tests et build

```powershell
cd C:\Users\chawk\labassit\labassist-ai\backend
.\.venv\Scripts\Activate.ps1
python -m pytest

cd C:\Users\chawk\labassit\labassist-ai\frontend
npm test
npm run build
```

`npm run build` vérifie TypeScript puis produit `frontend\dist`.

---

## 12. Dépannage

| Symptôme | Que faire |
|----------|-----------|
| `SECRET_KEY must be set` | Remplir `SECRET_KEY` dans `.env` (32 caractères minimum) puis relancer |
| Santé : erreur base `OperationalError` | PostgreSQL arrêté, ou `DATABASE_URL` incorrecte |
| Santé : erreur base `ProgrammingError` | Depuis `backend` : `python -m alembic upgrade head` |
| Chat : impossible de joindre Ollama | `ollama serve`, vérifier `OLLAMA_BASE_URL=http://127.0.0.1:11434` |
| Document en échec, HTTP 404 embeddings | `ollama pull bge-m3`, puis réindexer depuis l’interface |
| `ModuleNotFoundError: pandas` | Le backend n’utilise pas `.venv`. Relancer avec `lancer.bat` ou `.\.venv\Scripts\python.exe`
| Port 8000 ou 5173 déjà pris | Une fenêtre LabAssist tourne déjà : la réutiliser, ou la fermer avant de relancer |
| `lancer.ps1` ne s’exécute pas au double-clic | Utiliser `lancer.bat` (il contourne la stratégie d’exécution pour ce script seulement) |
| Réponses très lentes | Modèle plus léger : `ollama pull phi3:mini` et `OLLAMA_MODEL=phi3:mini` |
| Le lanceur s’arrête sur alembic | La base `labassist` n’existe pas ou le mot de passe de `DATABASE_URL` ne correspond pas |

---

## 13. Ordre de démarrage au quotidien

1. PostgreSQL (service Windows, en général déjà actif).
2. Ollama (application, ou `ollama serve`).
3. Double-clic sur `labassist-ai\lancer.bat`.
4. Navigateur : http://localhost:5173

Pour tout arrêter : fermer les fenêtres **LabAssist - Backend** et **LabAssist - Frontend**. PostgreSQL et Ollama peuvent rester ouverts.
