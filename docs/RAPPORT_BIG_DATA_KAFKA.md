# Rapport détaillé — Module Big Data & Kafka (LabAssist AI)

**Projet :** LabAssist AI  
**Module :** Big Data (Pandas / Spark / Parquet / Kafka)  
**Public :** documentation technique et démonstration  
**Dernière mise à jour :** décembre 2026  

---

## 1. Objectif du module

Le module **Big Data** permet d’analyser des jeux de données laboratoire **plus volumineux** que LabVision, sans cluster Hadoop et sans casser le reste de l’application.

| Besoin | Réponse LabAssist |
|--------|-------------------|
| Fichiers CSV / Excel / Parquet jusqu’à ~200 Mo | Upload disque + jobs asynchrones |
| Petite taille | Moteur **Pandas** |
| Grande taille (≥ 50 000 lignes) | Moteur **Spark local** (optionnel) |
| Sortie durable | Export **Parquet** + métriques en base |
| Flux temps réel | **Kafka** (optionnel) + page Streaming |
| Machine 16 Go RAM (Windows) | Spark/Kafka limités en mémoire ; modules désactivables |

**LabVision reste inchangé.** Big Data est un module frère (`/bigdata` UI, `/api/bigdata` API).

---

## 2. Architecture globale

```
Utilisateur (staff / admin)
        │
        ▼
React  /bigdata
  ├── Overview      → KPIs jobs + EPS Kafka
  ├── Upload & process → upload fichier + lancer job
  ├── Streaming     → métriques fenêtres Kafka (EPS, anomalies)
  └── History       → détail jobs + téléchargement Parquet
        │
        ▼
FastAPI  /api/bigdata
  ├── datasets/upload     → staging disque
  ├── jobs                → JobRunner (thread pool)
  │     ├── EngineRouter → Pandas | Spark
  │     ├── ParquetStore
  │     ├── NLP local (+ résumé Ollama optionnel)
  │     └── kafka_publisher  → topic labassist.lab.events
  └── streaming           → StreamProcessor (consumer Kafka)
        │
        ├── PostgreSQL / SQLite  (datasets, jobs, stream_metrics)
        └── Kafka KRaft local    (127.0.0.1:9092)  [optionnel]
```

### Fichiers clés côté backend

| Fichier | Rôle |
|---------|------|
| `backend/app/api/bigdata.py` | Routes HTTP |
| `backend/app/services/bigdata/service.py` | Façade upload / jobs / status |
| `backend/app/services/bigdata/job_runner.py` | Exécution async des analyses |
| `backend/app/services/bigdata/engine_router.py` | Choix Pandas / Spark |
| `backend/app/services/bigdata/pandas_engine.py` | QC Pandas |
| `backend/app/services/bigdata/spark_engine.py` | QC Spark local + JDK 17 |
| `backend/app/services/bigdata/parquet_store.py` | Écriture Parquet |
| `backend/app/services/bigdata/kafka_publisher.py` | **Publication** des lignes vers Kafka après un job |
| `backend/app/services/bigdata/streaming.py` | **Consumer** Kafka + agrégation par fenêtres |
| `backend/app/services/bigdata/demo_producer.py` | Producteur de démo (sans upload) |
| `scripts/setup-bigdata.ps1` | JDK 17 + deps PySpark / Kafka |
| `scripts/start-kafka.ps1` | Broker Kafka KRaft local |

---

## 3. Parcours utilisateur (UI)

1. Se connecter avec un compte **staff** ou **admin** (patient → 403).
2. Menu **Laboratory → Big Data**.
3. Badges attendus si tout est prêt :
   - **SPARK READY**
   - **KAFKA CONNECTED**
   - **STREAMING ACTIVE**
4. **Upload & process** : choisir un CSV → *Start processing*.
5. Le job passe `queued` → `running` → `completed`.
6. Onglet **Streaming** : Events / sec, Events (fenêtre), Anomalies se mettent à jour.
7. Onglet **History** : détail + téléchargement ZIP Parquet.

Jeux d’essai fournis :

- `docs/sample-datasets/bigdata-small.csv` — 500 lignes → Pandas  
- `docs/sample-datasets/bigdata-large.csv` — 60 000 lignes → Spark (si disponible)  

---

## 4. Moteurs d’analyse (Pandas / Spark)

### Règles de routage (`engine=auto`)

1. `pandas` → toujours Pandas.  
2. `spark` → Spark si disponible, sinon erreur claire.  
3. `auto` (défaut) :
   - si `row_count ≥ BIGDATA_SPARK_ROW_THRESHOLD` (50 000) et fichier CSV/Parquet → Spark si OK, sinon Pandas avec plafond + warning ;
   - sinon Pandas.

Excel est **toujours** traité en Pandas (pas de lecteur Excel natif Spark).

### Mesures typiques (machine de développement)

| Dataset | Lignes | Moteur | Durée | Quality | Anomalies |
|---------|--------|--------|-------|---------|-----------|
| bigdata-small.csv | 500 | pandas | ~90 ms | 98.5 | 2 |
| bigdata-large.csv | 60 000 | spark | ~15 s | 98.49 | ~264 |

Sur 16 Go RAM : `BIGDATA_SPARK_MASTER=local[1]`, `BIGDATA_SPARK_DRIVER_MEMORY=512m`.

---

## 5. Kafka — rapport détaillé

### 5.1 À quoi sert Kafka dans LabAssist ?

Kafka apporte un **canal d’événements laboratoire en streaming** :

- chaque mesure (sample, analyte, value…) est un **message JSON** ;
- un **consumer** dans le backend agrège ces messages par **fenêtres temporelles** ;
- l’UI **Streaming** affiche EPS (events/s), volume et anomalies.

Ce n’est **pas** obligatoire pour analyser un fichier (Pandas/Spark + Parquet marchent sans Kafka).  
Kafka ajoute la dimension **temps réel / démonstration streaming**.

### 5.2 Topologie locale (sans Docker)

```
┌────────────────────┐         topic              ┌─────────────────────────┐
│  Producteurs       │   labassist.lab.events     │  Consumer LabAssist     │
│                    │ ─────────────────────────► │  StreamProcessor        │
│ 1) kafka_publisher │     JSON rows              │  (thread daemon)        │
│    (après un job)  │                            │         │               │
│ 2) demo_producer   │                            │         ▼               │
│    (script démo)   │                            │  Fenêtres 15–60 s       │
└────────────────────┘                            │  → métriques API/UI     │
                                                  │  → bigdata_stream_metrics│
         Broker Kafka KRaft                       └─────────────────────────┘
         127.0.0.1:9092
         (scripts/start-kafka.ps1)
```

- **Mode KRaft** (sans ZooKeeper).  
- Heap Kafka limité à **512 Mo** pour cohabiter avec Spark sur 16 Go.  
- Dépendance Python : `kafka-python` (`requirements-bigdata.txt`).

### 5.3 Format d’un événement

```json
{
  "timestamp": "2026-03-01T00:00:00Z",
  "sample_id": "S10000",
  "analyte": "glucose_mmol_l",
  "value": 5.42,
  "unit": "mmol_l",
  "instrument": "Cobas-8000",
  "source": "bigdata_job",
  "job_id": 8
}
```

Colonnes CSV attendues (ou équivalentes) : `sample_id`, `collected_at` / `timestamp`, `analyte`, `value`, `unit`, `instrument`.

### 5.4 Deux façons d’alimenter le stream

| Source | Quand | Comment |
|--------|-------|---------|
| **Upload & process** | Après un job **completed** | `kafka_publisher.publish_dataset_events()` envoie jusqu’à **2 500** lignes du fichier vers le topic |
| **demo_producer** | Manuellement | `python -m app.services.bigdata.demo_producer --rate 20 --seconds 60` |

**Point important (corrigé fin 2026) :**  
auparavant, Kafka était « CONNECTED » mais l’upload **ne publiait rien** → Events/sec restait à 0.  
Désormais, **traiter un fichier publie automatiquement** des événements sur le topic.

### 5.5 Consumer (`StreamProcessor`)

Fichier : `backend/app/services\bigdata\streaming.py`.

Comportement :

1. Au démarrage de l’app (si `BIGDATA_KAFKA_ENABLED=true` et port 9092 ouvert) → thread `bigdata-kafka`.
2. Consomme `labassist.lab.events` (groupe `labassist-bigdata`).
3. Pour chaque message :
   - parse JSON ;
   - compte événements / invalides ;
   - détecte anomalies selon l’analyte (bandes réalistes glucose, créatinine, sodium, potassium).
4. **Mise à jour live** toutes les ~5 s (mémoire) pour que l’UI ne reste pas à 0 pendant toute la fenêtre.
5. **Flush** de fenêtre (défaut 60 s, configurable) → mémoire + table `bigdata_stream_metrics`.
6. L’API préfère la **dernière fenêtre non vide** pour l’affichage des KPI (évite un retour à 0 entre deux rafales).

### 5.6 Détection d’anomalies (streaming)

| Analyte | Hors norme si… |
|---------|----------------|
| glucose | &lt; 2 ou &gt; 15 |
| creatinine | &lt; 30 ou &gt; 200 |
| sodium | &lt; 120 ou &gt; 160 |
| potassium | &lt; 2.5 ou &gt; 6.5 |
| autre | &lt; 2 ou &gt; 30 |

Ce sont des **heuristiques de démo**, pas un diagnostic clinique.

### 5.7 Vérifier que Kafka marche

```powershell
# 1) Broker
powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1

# 2) Status API (compte staff)
# GET /api/bigdata/status
# → kafka_reachable: true, streaming_active: true

# 3) Soit producer démo :
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.services.bigdata.demo_producer --rate 25 --seconds 40

# 4) Soit Upload & process d’un CSV dans l’UI

# 5) GET /api/bigdata/streaming
# → latest_events > 0, latest_events_per_second > 0
```

**Résultat de test mesuré :** upload `bigdata-small.csv` → job completed → **500** events publiés → Streaming : **500** events, **~33.3**/s, **2** anomalies.

---

## 6. API (résumé)

Toutes les routes exigent un JWT **staff/admin**.

| Méthode | Route | Rôle |
|---------|-------|------|
| GET | `/api/bigdata/status` | Spark / Kafka / limites |
| GET | `/api/bigdata/overview` | KPIs agrégés |
| POST | `/api/bigdata/datasets/upload` | Upload fichier |
| POST | `/api/bigdata/jobs` | Lancer analyse |
| GET | `/api/bigdata/jobs/{id}` | Détail job (+ `kafka_events_published`) |
| GET | `/api/bigdata/jobs/{id}/download` | ZIP Parquet |
| GET | `/api/bigdata/streaming` | Métriques Kafka live |
| DELETE | `/api/bigdata/jobs/{id}` | Supprimer job |

---

## 7. Variables d’environnement

| Variable | Exemple | Signification |
|----------|---------|---------------|
| `BIGDATA_ENABLED` | `true` | Active le module |
| `BIGDATA_SPARK_ENABLED` | `true` | Autorise Spark |
| `BIGDATA_SPARK_MASTER` | `local[1]` | Master Spark embarqué |
| `BIGDATA_SPARK_DRIVER_MEMORY` | `512m` | Heap driver (16 Go RAM) |
| `BIGDATA_SPARK_ROW_THRESHOLD` | `50000` | Seuil auto Spark |
| `BIGDATA_KAFKA_ENABLED` | `true` | Active Kafka |
| `BIGDATA_KAFKA_BROKERS` | `127.0.0.1:9092` | Brokers |
| `BIGDATA_KAFKA_TOPIC` | `labassist.lab.events` | Topic |
| `BIGDATA_KAFKA_GROUP_ID` | `labassist-bigdata` | Consumer group |
| `BIGDATA_STREAM_WINDOW_SECONDS` | `60` | Fenêtre d’agrégation |

Prérequis Windows :

- JDK **17** dans `tools/jdk-17` (`JAVA_HOME`) — pas Java 25.  
- `tools/hadoop/bin/winutils.exe` (`HADOOP_HOME`) pour Spark.  
- Git Bash pour `start-kafka.ps1`.

---

## 8. Installation rapide

```powershell
cd labassist-ai

# Dépendances + JDK 17 portable
powershell -ExecutionPolicy Bypass -File .\scripts\setup-bigdata.ps1

# Broker Kafka
powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1

# Backend + frontend
.\lancer.bat
# ou : powershell -ExecutionPolicy Bypass -File .\lancer.ps1
```

Ouvrir http://127.0.0.1:5173 → Big Data.

Comptes démo (après `seed --demo`) :

| Email | Mot de passe | Accès Big Data |
|-------|--------------|----------------|
| `admin@labassist.local` | voir `ADMIN_PASSWORD` dans `.env` | oui |
| `staff@labassist.local` | voir `DEMO_USER_PASSWORD` dans `.env` | oui |
| `patient@labassist.local` | idem staff | non (403) |

---

## 9. Sécurité

- Accès **staff/admin** uniquement.  
- Datasets / jobs **scopés par propriétaire**.  
- Contrôle d’extension, taille max, chemins relatifs (pas de path traversal).  
- Timeout de job ; rétention et purge staging / Parquet.  
- Les erreurs client **n’exposent pas** de chemins absolus.  
- Le résumé IA n’envoie à Ollama que des **agrégats**, pas les lignes brutes.

---

## 10. Mode dégradé

| Composant absent | Comportement |
|------------------|--------------|
| Spark / JDK | Jobs en Pandas ; badge Spark non ready |
| Kafka / port 9092 | Analyse fichiers OK ; Streaming offline |
| Ollama | Jobs OK ; résumé IA indisponible (« Degraded » sur le chat) |
| Postgres | Possible SQLite de démo pour tests locaux |

L’absence de Kafka **ne bloque pas** LabVision ni le chat.

---

## 11. Documentation liée

| Document | Contenu |
|----------|---------|
| [BIG_DATA_ARCHITECTURE.md](BIG_DATA_ARCHITECTURE.md) | Architecture (EN) |
| [BIG_DATA_SETUP.md](BIG_DATA_SETUP.md) | Installation Windows |
| [BIG_DATA_TESTING.md](BIG_DATA_TESTING.md) | Scénarios de test |
| [RAPPORT_PLATEFORME.md](RAPPORT_PLATEFORME.md) | Vue plateforme globale |
| `docs/screenshots/bigdata-*.png` | Captures UI |

---

## 12. Synthèse

1. **Big Data** = upload → job async → Pandas/Spark → Parquet + qualité.  
2. **Kafka** = bus d’événements labo ; consumer → fenêtres → page Streaming.  
3. **Lien upload ↔ streaming** : après chaque job réussi, les lignes sont publiées sur `labassist.lab.events`.  
4. Kafka est **optionnel** mais, une fois activé + broker démarré, le flux se voit dans l’UI après un *Start processing*.  

Fin du rapport.
