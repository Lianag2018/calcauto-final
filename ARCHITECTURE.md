# CalcAuto AiPro - Architecture & Guide de Deploiement

> Document complet pour comprendre, deployer et maintenir l'application de maniere independante.
> Derniere mise a jour : 20 novembre 2026
>
> **Regle : ce fichier est mis a jour dans la meme PR que tout changement** qui touche
> l'hebergement, le deploiement, les tests, les routes, la base ou les acces.
> Une PR qui change l'un de ces points sans toucher ce fichier n'est pas complete.
> Aucun mot de passe, jeton ou cle n'est ecrit ici.

---

## Table des matieres

1. [Vue d'ensemble](#1-vue-densemble)
2. [Architecture Backend (FastAPI)](#2-architecture-backend-fastapi)
3. [Architecture Frontend (Expo React)](#3-architecture-frontend-expo-react)
4. [Base de donnees (MongoDB)](#4-base-de-donnees-mongodb)
5. [Deploiement](#5-deploiement)
6. [Variables d'environnement](#6-variables-denvironnement)
7. [Flux de donnees](#7-flux-de-donnees)
8. [Maintenance et operations courantes](#8-maintenance-et-operations-courantes)
9. [Depannage](#9-depannage)
10. [CI/CD Pipeline](#10-cicd-pipeline)

---

## 1. Vue d'ensemble

**CalcAuto AiPro** est une application full-stack de financement vehiculaire composee de 3 parties :

```
┌─────────────────┐       ┌─────────────────┐       ┌─────────────────┐
│   FRONTEND      │       │   BACKEND       │       │   BASE DE       │
│   (Vercel)      │──────>│   (Render)      │──────>│   DONNEES       │
│   Expo/React    │       │   FastAPI       │       │   (MongoDB      │
│   TypeScript    │       │   Python 3.11   │       │    Atlas)       │
└─────────────────┘       └─────────────────┘       └─────────────────┘
                                   │
                          ┌────────┴────────┐
                          │  FICHIERS JSON  │
                          │  (Programmes,   │
                          │  Residuels, KM) │
                          └─────────────────┘
```

| Composant | Technologie | Hebergement |
|-----------|-------------|-------------|
| Frontend  | Expo (React Native for Web) + TypeScript | Vercel |
| Backend   | FastAPI + Python 3.11 + pdfplumber | Render |
| Base de donnees | MongoDB Atlas | MongoDB Atlas (cloud) |
| Stockage fichiers | JSON locaux + Supabase | Supabase |

**Depot GitHub (compte `Lianag2018`) :** un seul, `Lianag2018/calcauto-final`
(`backend/` et `frontend/`). Le depot est public : jamais de PDF Stellantis ni de secret.

### Etat reel de la production (verifie le 19 novembre 2026)

Chemin suivi par le cellulaire et le Bureau web :

```
Appli eTradeValue -> Bureau web (app.etradevalue.ca)
   -> calcauto-final.vercel.app            (ecran, Vercel)
   -> /api/* (rewrite Vercel)
   -> calcauto-aipro (Render, plan gratuit, deploiement auto sur main)
   -> MongoDB Atlas
```

Doublons encore en vie, a retirer selon le plan (un seul service) :

| Doublon | Etat |
|---------|------|
| `calcauto-final-backend.onrender.com` | Meme code, meme base. Compte Render de Daniel (courriel Gmail), espace « My Workspace », plan Starter (payant), deploiement auto sur `main`. Ne recoit plus le trafic. A suspendre une fois `calcauto-aipro` passe au plan payant et ses journaux restes vides quelques jours. |
| `calcauto-app/` dans `kenbot-dashboard-api` (`/api/calc/*`) | Ancienne copie. Plus de trafic du cellulaire depuis le 15 novembre 2026. |
| `calcauto-pro-luxurahair.vercel.app` | Redirige. |

`calcauto-aipro` est dans l'autre compte Render (« Daniel's workspace »), plan gratuit.

Qui parle a quel serveur (verifie le 20 novembre 2026) :

| Appelant | Serveur vise |
|----------|--------------|
| Ecran CalcAuto (rewrite Vercel) | `calcauto-aipro` |
| Lien eTradeValue (`calcauto_link.py` de Kenbot) | `calcauto-aipro` |
| Outils du Mac : veille TAQ, planificateur TAQ, ecriture des codes DealerConnect | `calcauto-aipro` (depuis le 20 novembre 2026) |
| Kenbot `CALCAUTO_BACKEND_URL` (passerelle `/api/proxy/calcauto/*`, page d'etat) | jumeau par defaut dans le code ; valeur sur Render a confirmer. Passerelle sans appel depuis le 13 novembre. |

### Veille automatique TAQ (Mac de Daniel)

- Tache `com.dgauto.taq-veille` (launchd), toutes les 30 minutes : `~/.dgauto-agent/taq/taq_planif.py`.
- Lance le releve TAQ et l'ecriture des residuels si une demande est en attente sur le serveur
  (`GET /api/sci/taq-check`, apres le depot d'un PDF SCI) ou le 15 et le 21 du mois, entre 7 h et 20 h.
- Un seul lancement a la fois ; apres un echec, pas de nouvel essai avant 3 h.
- Journal : `~/.dgauto-agent/taq/planif.out.log` ; rapports : `~/.dgauto-agent/taq/rapports/`.
- La cle de veille est lue au trousseau du Mac ; le serveur n'en garde que l'empreinte.
- Versions absentes du guide PDF (28 dec. 2026) : une version que TAQ offre avec le programme du mois en cours, lue
  sur ses 9 termes, part marquee `taq_only` ; le serveur l'ajoute au guide servi (`services/residual_overrides.py`),
  dans `/api/sci/residuals` et `/api/sci/vehicle-hierarchy`. Jamais un programme d'un autre mois. Une version
  douteuse est laissee de cote seule (`added_refused`) ; plus de 40 ajouts font refuser le releve.
- Le releve vaut aussi pour un guide recopie du meme mois (« Janvier 2027 (copié de Décembre 2026) »).
- Limite : l'ajout donne le residuel seulement. Sans ligne de programme (taux, rabais) pour la version, le
  calculateur ne peut pas en tirer un paiement (Durango R/T 2026).
- Les codes de modele et couleurs DealerConnect ne sont pas encore automatiques.

Cible : un depot, un serveur, un ecran, une base, multi-concession (rien de fige a
Kennebec dans le nouveau code), avec un environnement d'essai avant la production.

---

## 2. Architecture Backend (FastAPI)

### Structure des fichiers

```
backend/
├── server.py                 # Point d'entree principal (FastAPI app)
├── database.py               # Connexion MongoDB + configuration globale
├── models.py                 # Modeles Pydantic (validation des donnees)
├── dependencies.py           # Fonctions utilitaires (auth, calculs)
├── validation.py             # Validation de donnees
├── vin_utils.py              # Utilitaires VIN (decodage vehicule)
├── product_code_lookup.py    # Referentiel codes produits FCA
├── fca_parser.py             # Parseur legacy de programmes FCA
│
├── routers/                  # Endpoints API (chaque fichier = un groupe)
│   ├── auth.py               # /api/auth/* (register, login, logout ; demo-login repond 410)
│   ├── programs.py           # /api/programs, /api/calculate, /api/periods
│   ├── submissions.py        # /api/submissions (CRM: soumissions clients)
│   ├── contacts.py           # /api/contacts (carnet d'adresses)
│   ├── inventory.py          # /api/inventory (gestion vehicules en stock)
│   ├── invoice.py            # /api/invoice/scan (scanner factures OCR/IA)
│   ├── email.py              # /api/email/send (envoi emails de calcul)
│   ├── import_wizard.py      # /api/scan-pdf, /api/extract-pdf-async, /api/upload-residual-guide
│   ├── sci.py                # /api/sci/* (taux location SCI, residuels, calculs)
│   ├── corrections.py        # /api/corrections/* (corrections manuelles des taux)
│   └── admin.py              # /api/admin/* (gestion utilisateurs, stats)
│
├── services/
│   ├── pdfplumber_parser.py  # Parseur PDF principal (retail + lease + residuels + TOC)
│   ├── email_service.py      # Service SMTP (envoi emails via Gmail)
│   ├── storage.py            # Service Supabase (sync fichiers JSON)
│   └── window_sticker.py     # Recuperation Window Sticker Stellantis
│
├── data/                     # Fichiers de donnees (generes automatiquement)
│   ├── sci_residuals_{mois}{annee}.json      # Residuels par vehicule/trim
│   ├── sci_lease_rates_{month}{year}.json    # Taux de location SCI
│   ├── km_adjustments_{month}{year}.json     # Ajustements 12k/18k km
│   ├── program_meta_{month}{year}.json       # Metadonnees evenement (banniere)
│   ├── code_program_mapping.json             # Mapping codes FCA
│   └── fca_product_codes*.json               # Codes produits FCA
│
├── tests/                    # Tests automatises (voir section 10)
│   ├── conftest.py           # Tri : hors reseau / integration / quarantaine
│   ├── test_tri_des_tests.py # Echoue si un test reseau n'est pas classe
│   └── test_*.py             # 20 fichiers hors reseau, 28 d'integration
│
├── requirements.txt          # Dependances Python
├── Procfile                  # Commande de demarrage (Render)
├── render.yaml               # Configuration Render
└── runtime.txt               # Version Python (3.11.4)
```

### Fichiers cles expliques

#### `server.py` - Point d'entree
C'est le fichier principal qui demarre l'application FastAPI. Il:
- Cree l'application FastAPI
- Importe et enregistre tous les routers sous le prefixe `/api`
- Configure le CORS (Cross-Origin Resource Sharing) pour permettre au frontend de communiquer
- Gere la fermeture propre de la connexion MongoDB

**Tous les endpoints API sont prefixes par `/api`** grace a la ligne :
```python
api_router = APIRouter(prefix="/api")
```

#### `database.py` - Configuration
Ce fichier gere :
- La connexion a MongoDB via `motor` (driver async)
- La lecture des variables d'environnement (`.env`)
- Les constantes globales : `ADMIN_PASSWORD`, `OPENAI_API_KEY`, `SMTP_*`

#### `models.py` - Modeles de donnees
Definit tous les schemas Pydantic pour la validation :
- `VehicleProgram` : Programme de financement (marque, modele, trim, taux Option 1/2, bonus cash, sort_order)
- `Submission` : Soumission client (CRM)
- `InventoryVehicle` : Vehicule en inventaire
- `User` : Utilisateur de l'application
- `Contact` : Contact importe
- Et d'autres modeles de requete/reponse...

#### `dependencies.py` - Utilitaires
Contient :
- `hash_password()` : Hachage de mot de passe (SHA256)
- `generate_token()` : Generation de jetons d'authentification
- `get_current_user()` : Middleware d'authentification
- `calculate_monthly_payment()` : Formule d'amortissement pour les paiements
- `get_rate_for_term()` : Extraction du taux pour un terme donne

### Endpoints API principaux

| Methode | Endpoint | Description |
|---------|----------|-------------|
| POST | `/api/auth/register` | Inscription d'un utilisateur |
| POST | `/api/auth/login` | Connexion (retourne un token) |
| POST | `/api/auth/demo-login` | Fermee le 27 nov. 2026 (410). Essais : compte `claude` |
| GET | `/api/programs` | Liste des programmes de financement (tries par sort_order) |
| GET | `/api/periods` | Periodes disponibles (mois/annee) |
| POST | `/api/calculate` | Calcul de financement pour un vehicule |
| POST | `/api/scan-pdf` | Scan un PDF retail, detecte les pages via la TOC |
| POST | `/api/extract-pdf-async` | Extraction async des programmes retail + comparaison mois precedent |
| GET | `/api/extract-task/{id}` | Poll le statut d'une extraction async |
| POST | `/api/upload-residual-guide` | Upload guide residuel (auto-detect, multi-mois, comparaison) |
| GET | `/api/sci/residuals` | Valeurs residuelles SCI (avec ajustements KM) |
| GET | `/api/sci/lease-rates` | Taux de location SCI |
| POST | `/api/sci/calculate-lease` | Calcul de location SCI |
| GET | `/api/program-meta` | Metadonnees evenement (banniere, loyalty, 90j) |
| PUT | `/api/programs/reorder` | Reordonnement des programmes (admin) |
| GET/POST | `/api/inventory` | Gestion de l'inventaire vehiculaire |
| POST | `/api/inventory/shared/dealerconnect` | Recoit la liste complete de DealerConnect (cle de veille ; `dry_run` pour un essai a blanc) |
| POST | `/api/invoice/scan` | Scanner une facture (OCR) |
| POST | `/api/email/send` | Envoyer un calcul par email |
| GET/POST | `/api/submissions` | Gestion des soumissions (CRM) |
| GET/POST | `/api/contacts` | Gestion des contacts |
| GET/POST | `/api/corrections` | Corrections manuelles des taux |
| GET | `/api/admin/users` | Liste des utilisateurs (admin) |
| GET | `/api/admin/stats` | Statistiques globales (admin) |

### Fonctionnalites cles du parseur PDF (`pdfplumber_parser.py`)

| Fonctionnalite | Description |
|----------------|-------------|
| **Detection TOC** | Parse la table des matieres (page 2) pour localiser les sections |
| **Extraction retail** | Programmes Option 1/2, consumer cash, bonus cash |
| **Extraction SCI Lease** | Taux standard/alternatif, lease cash |
| **Extraction residuels** | Par vehicule, trim, body style, annee modele |
| **Ajustements KM** | Regles 12k/18k depuis le guide residuel |
| **Detection plage dates** | "Effective: Mar 01 - Apr 30" → sauvegarde multi-mois |
| **Comparaison** | Ameliores/deteriores/nouveaux/retires vs mois precedent |
| **Key Incentives** | Parse les incentifs cles (bonus cash after tax, etc.) |

---

## 3. Architecture Frontend (Expo React)

### Structure des fichiers

```
frontend/
├── app/
│   ├── _layout.tsx              # Layout racine (authentification, navigation)
│   ├── login.tsx                # Page de connexion
│   ├── import.tsx               # Page d'import de programmes et residuels
│   ├── manage.tsx               # Page de gestion
│   └── (tabs)/
│       ├── _layout.tsx          # Configuration des onglets (barre de navigation)
│       ├── index.tsx            # Onglet "Calcul" (calculateur principal, ~3700 lignes)
│       ├── inventory.tsx        # Onglet "Inventaire"
│       ├── clients.tsx          # Onglet "CRM" (soumissions + contacts)
│       └── admin.tsx            # Onglet "Admin" (visible admin seulement)
│
├── src/
│   ├── components/
│   │   ├── EventBanner.tsx      # Banniere dynamique (evenement, loyalty, 90j)
│   │   ├── AnimatedSplashScreen.tsx
│   │   ├── EmailModal.tsx
│   │   ├── FilterBar.tsx
│   │   ├── LanguageSelector.tsx
│   │   └── calculator/          # Composants du calculateur
│   │
│   ├── context/
│   │   └── AuthContext.tsx       # Contexte d'authentification (login, token, billet eTradeValue)
│   │
│   └── hooks/
│       ├── useCalculator.ts     # Hook du calculateur (loyalty, deferred payment)
│       ├── useFinancingCalculation.ts
│       ├── useNetCost.ts
│       └── usePrograms.ts
│
├── utils/
│   ├── api.ts                   # Configuration de l'URL backend
│   ├── leaseCalculator.ts       # Calculs de location (matching trim, residuels)
│   └── i18n.ts                  # Internationalisation (FR/EN)
│
├── types/
│   └── calculator.ts            # Types TypeScript du calculateur
│
├── assets/                      # Images et polices
├── package.json                 # Dependances NPM
├── vercel.json                  # Configuration de deploiement Vercel
├── app.json                     # Configuration Expo
└── tsconfig.json                # Configuration TypeScript
```

### Fichiers cles expliques

#### `utils/api.ts` - Communication avec le backend
Ce fichier determine l'URL du backend :
- **Sur le web (Vercel):** Utilise `window.location.origin` (les appels API sont rediriges vers Render via les `rewrites` de Vercel)
- **En developpement:** Utilise `EXPO_PUBLIC_BACKEND_URL` ou `http://localhost:8001`

#### `contexts/AuthContext.tsx` - Authentification
Gere tout le cycle d'authentification :
- Stockage du token (localStorage sur web, AsyncStorage sur mobile)
- Login/Logout/Register
- Verification automatique du token au demarrage
- Detection du role admin

#### `components/LogoOpening.tsx` - Ouverture : logo eTradeValue anime (3 dec. 2026)
Remplace le compte-tours RPM partout ou il s'ouvrait : ecran d'attente (`app/_layout.tsx`), ecran du calculateur (`AnimatedSplashScreen`, `OpeningMark`) et ecran de connexion (`app/login.tsx`). Le logo reste tel quel (rectangle, texte a gauche) ; seule l'auto du logo entre par la droite, se gare dans le cadran et allume ses phares avant et ses feux arriere. Images tirees du logo d'origine : `assets/images/etradevalue-fond.jpg` (logo sans l'auto), `etradevalue-auto.png` (auto decoupee, x 700, y 160, 460 x 180 sur 1234 x 366), `etradevalue-phares.png` (lumiere, bande qui deborde de 280 a gauche pour le faisceau). L'auto n'entre qu'une fois par chargement de page : les ecrans suivants la reprennent garee, pour ne jamais voir deux ouvertures de suite. Mouvement reduit du telephone : image fixe, phares allumes. Le petit cadran de 26 px dans l'en-tete du calculateur (`GaugeMark size={26}`) reste : c'est une icone, pas une ouverture.

#### `app/(tabs)/_layout.tsx` - Navigation
Configure les 4 onglets de l'application :
1. **Calcul** (`index.tsx`) - Calculateur de financement. Accessoires (2 dec. 2026) : la description prend la place libre (`minWidth: 0`), le prix garde 96 px, pour que le prix reste visible sur un cellulaire.
2. **Inventaire** (`inventory.tsx`) - Gestion du stock
3. **CRM** (`clients.tsx`) - Clients et soumissions. Une seule liste (2 dec. 2026, `utils/clientOrder.ts`) : plus de bouton « Tous » / « Contacts d'evaluation ». Les clients qui ont une soumission ou une evaluation d'abord, de l'activite la plus recente a la plus vieille ; les simples contacts ensuite, par ordre alphabetique. Le cadre « Relier mon compte » est DANS la liste, apres les contacts (30 nov. 2026) : fixe au-dessus, il cachait les contacts sur cellulaire.
4. **Admin** (`admin.tsx`) - Administration (visible uniquement pour les admins)

#### `app/(tabs)/index.tsx` - Calculateur principal
C'est le fichier le plus important et le plus volumineux (~3000+ lignes). Il gere :
- Selection du vehicule (marque, modele, trim)
- Calcul des paiements (financement + location)
- Comparaison Option 1 vs Option 2
- Partage par SMS/screenshot
- Integration avec l'inventaire

#### `vercel.json` - Configuration Vercel
```json
{
  "buildCommand": "npx expo export -p web",
  "outputDirectory": "dist",
  "framework": null,
  "rewrites": [
    { "source": "/api/(.*)", "destination": "https://calcauto-final-backend.onrender.com/api/$1" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```
- **buildCommand:** Compile le frontend Expo en site web statique
- **outputDirectory:** Le dossier `dist/` contient les fichiers compiles
- **rewrites:** 
  - Toute requete commencant par `/api/` est redirigee vers le backend Render
  - Toute autre requete sert `index.html` (Single Page Application)

---

## 4. Base de donnees (MongoDB)

### Connexion
L'application utilise **MongoDB Atlas** (cloud) via le driver `motor` (async Python).

La chaine de connexion est stockee dans la variable `MONGO_URL` du fichier `.env` backend.

### Collections principales

| Collection | Description | Champs cles |
|------------|-------------|-------------|
| `programs` | Programmes de financement | `id`, `brand`, `model`, `trim`, `year`, `consumer_cash`, `bonus_cash`, `option1_rates`, `option2_rates`, `sort_order`, `program_month`, `program_year` |
| `trim_orders` | Ordre des trims par modele | `brand`, `model`, `year`, `trims` (liste ordonnee) |
| `users` | Comptes utilisateurs | `id`, `name`, `email`, `password_hash`, `is_admin`, `is_blocked` |
| `tokens` | Tokens d'authentification | `user_id`, `token`, `created_at` |
| `submissions` | Soumissions clients (CRM) | `id`, `owner_id`, `client_name`, `client_phone`, `vehicle_*`, `payment_*`, `status` |
| `contacts` | Contacts importes | `id`, `owner_id`, `name`, `phone`, `email` |
| `inventory` | Vehicules en stock | `id`, `owner_id`, `stock_no`, `vin`, `brand`, `model`, `msrp`, `status` |
| `dealerconnect_vehicles` | Liste complete de DealerConnect : en stock, en route, en construction (remplacee en entier a chaque releve) | `owner_id`, `vin`, `year`, `model_code`, `status`, `stage`, `paint`, `interior`, `paint_name`, `interior_name`, `package`, `ordered_for` (client inscrit, « Commandé pour ») |
| `stock_numbers` | Numéro de stock tapé à la main pour un NIV DealerConnect que le site n'affiche pas encore (22 déc. 2026) | `owner_id` (SHARED_OWNER), `vin`, `stock_no`, `set_by`, `set_at` |
| `vehicle_options` | Options/equipements | `stock_no`, `product_code`, `description`, `amount` |
| `window_stickers` | Window Stickers caches | `vin`, `data`, `images` |
| `parsing_metrics` | Metriques de scan OCR | `owner_id`, `vin`, `score`, `status`, `duration_sec` |

### Tri logique (sort_order)
Le champ `sort_order` dans la collection `programs` determine l'ordre d'affichage des vehicules. Cet ordre est base sur le document PDF officiel d'incentives FCA/Stellantis, et non pas alphabetique.

La collection `trim_orders` stocke l'ordre de reference pour chaque marque/modele, ce qui permet de recalculer automatiquement le `sort_order` lors de futurs imports.

---

## 5. Deploiement

### 5.1 GitHub

Le code source est stocke dans vos repositories GitHub sous le compte `Lianag2018`.

**Structure recommandee :** 2 repositories separes pour faciliter le deploiement :
- Un repository pour le **backend** (contenu du dossier `backend/`)
- Un repository pour le **frontend** (contenu du dossier `frontend/`)

#### Pousser le code vers GitHub
```bash
# Depuis le dossier backend/
cd backend
git init
git remote add origin https://github.com/Lianag2018/calcauto-backend.git
git add .
git commit -m "Initial commit"
git push -u origin main

# Depuis le dossier frontend/
cd frontend
git init
git remote add origin https://github.com/Lianag2018/calcauto-frontend.git
git add .
git commit -m "Initial commit"
git push -u origin main
```

> **Note :** Sur la plateforme Emergent, utilisez le bouton "Save to GitHub" dans l'interface pour pousser automatiquement votre code.

---

### 5.2 Backend sur Render

#### Etape 1 : Creer un compte Render
Allez sur [render.com](https://render.com) et connectez-vous avec votre compte GitHub.

#### Etape 2 : Creer un nouveau "Web Service"
1. Cliquez sur **"New +"** > **"Web Service"**
2. Connectez votre repository GitHub `calcauto-backend`
3. Configurez :

| Parametre | Valeur |
|-----------|--------|
| **Name** | `calcauto-backend` (ou un nom de votre choix) |
| **Region** | `Oregon (US West)` (ou la plus proche) |
| **Branch** | `main` |
| **Root Directory** | *(laisser vide si le repo contient directement les fichiers backend)* |
| **Runtime** | `Python 3` |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `uvicorn server:app --host 0.0.0.0 --port $PORT` |

#### Etape 3 : Variables d'environnement
Dans la section **"Environment"** de Render, ajoutez :

| Variable | Description | Exemple |
|----------|-------------|---------|
| `MONGO_URL` | Chaine de connexion MongoDB Atlas | `mongodb+srv://user:pass@cluster.mongodb.net/` |
| `DB_NAME` | Nom de la base de donnees | `calcauto_prod` |
| `ADMIN_PASSWORD` | Mot de passe admin pour les imports | *(valeur secrete, dans Render)* |
| `OPENAI_API_KEY` | Cle API OpenAI (pour OCR/IA) | `sk-proj-...` |
| `GOOGLE_VISION_API_KEY` | Cle API Google Cloud Vision (OCR) | `AIzaSy...` |
| `SMTP_EMAIL` | Email Gmail pour envoi | `danielgiroux007@gmail.com` |
| `SMTP_PASSWORD` | Mot de passe d'application Gmail | `xxxx xxxx xxxx xxxx` |
| `SMTP_HOST` | Serveur SMTP | `smtp.gmail.com` |
| `SMTP_PORT` | Port SMTP | `587` |

> **Important :** Pour `SMTP_PASSWORD`, vous devez generer un **mot de passe d'application** dans les parametres de securite de votre compte Google (Parametres > Securite > Verification en 2 etapes > Mots de passe d'application).

#### Etape 4 : Deploiement automatique
- Render deploie automatiquement a chaque `git push` sur la branche `main`
- L'URL de votre backend sera quelque chose comme : `https://calcauto-backend.onrender.com`
- Testez avec : `https://votre-backend.onrender.com/api/ping` (devrait retourner `{"status": "ok"}`)

#### Fichiers de configuration Render
Le repository contient deja les fichiers necessaires :
- **`Procfile`** : `web: uvicorn server:app --host 0.0.0.0 --port $PORT`
- **`runtime.txt`** : `python-3.11.4`
- **`render.yaml`** : Configuration declarative complete

---

### 5.3 Frontend sur Vercel

#### Etape 1 : Creer un compte Vercel
Allez sur [vercel.com](https://vercel.com) et connectez-vous avec votre compte GitHub.

#### Etape 2 : Importer le projet
1. Cliquez sur **"Add New..."** > **"Project"**
2. Selectionnez votre repository `calcauto-frontend`
3. Vercel detectera automatiquement la configuration grace au fichier `vercel.json`

#### Etape 3 : Configuration du build
Vercel utilisera automatiquement `vercel.json`, mais verifiez que :

| Parametre | Valeur |
|-----------|--------|
| **Build Command** | `npx expo export -p web` |
| **Output Directory** | `dist` |
| **Framework Preset** | `Other` (pas React, pas Next.js) |
| **Install Command** | `yarn install` (par defaut) |

#### Etape 4 : Configuration des rewrites (CRUCIAL)
Le fichier `vercel.json` contient deja les regles de redirection :

```json
{
  "rewrites": [
    { "source": "/api/(.*)", "destination": "https://calcauto-final-backend.onrender.com/api/$1" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

**Vous devez mettre a jour l'URL de destination** avec l'URL reelle de votre backend Render :
```json
"destination": "https://VOTRE-BACKEND.onrender.com/api/$1"
```

Cette configuration fait en sorte que :
- Les appels a `/api/*` sont rediriges vers votre backend Render
- Toutes les autres requetes servent l'application frontend (SPA)

#### Etape 5 : Deploiement automatique
- Vercel deploie automatiquement a chaque `git push` sur la branche `main`
- L'URL sera quelque chose comme : `https://calcauto-frontend.vercel.app`
- Vous pouvez ajouter un domaine personnalise dans les parametres Vercel

---

## 6. Variables d'environnement

### Backend (`.env`)

```env
MONGO_URL=mongodb+srv://user:password@cluster.mongodb.net/
DB_NAME=calcauto_prod
ADMIN_PASSWORD=<valeur secrete>
OPENAI_API_KEY=sk-proj-...
GOOGLE_VISION_API_KEY=AIzaSy...
SMTP_EMAIL=danielgiroux007@gmail.com
SMTP_PASSWORD=xxxx xxxx xxxx xxxx
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
```

> **MONGO_URL :** Obtenez cette URL depuis votre dashboard MongoDB Atlas :
> 1. Connectez-vous a [cloud.mongodb.com](https://cloud.mongodb.com)
> 2. Cliquez sur **"Connect"** pour votre cluster
> 3. Choisissez **"Connect your application"**
> 4. Copiez la chaine de connexion et remplacez `<password>` par votre mot de passe

### Frontend
Le frontend n'a **pas besoin de variables d'environnement en production** sur Vercel. La communication avec le backend se fait via les `rewrites` de `vercel.json`.

Pour le developpement local uniquement :
```env
EXPO_PUBLIC_BACKEND_URL=http://localhost:8001
```

---

## Identite d'un client corrigee depuis eTradeValue (10 dec. 2026)

`POST /api/etv/crm-client`, appele par eTradeValue seulement (signature `CALCAUTO_LINK_SECRET`, prefixe `client:`).
Service `backend/services/etv_client.py`. Une seule operation pour deux usages :

- **Changer le nom** (achat fait a un autre nom) et **fusionner deux fiches** du meme client :
  les calculs (`submissions.client_name`, `client_phone`) et les contacts (`contacts.name`, `phone`) du
  client « de » prennent le nom et le telephone « vers ».
- Meme client = meme telephone (10 derniers chiffres) ; sans telephone, meme nom.
- Seulement les fiches des vendeurs de la concession demandee ; un conseiller ne touche que les siennes.
- Rien n'est efface : chaque fiche garde l'ancien nom et l'ancien telephone dans `client_previous`
  (date, personne). Aucun calcul ni contact n'est supprime. Rien n'est envoye au client.
- Deuxieme nom (10 dec.) : si la demande porte `second_name`, il est inscrit sur les memes fiches
  (`client_second_name` d'un calcul, `second_name` d'un contact), meme si le nom ne change pas ; vide = efface.
  Le fil d'equipe (`etv_team`) le renvoie a eTradeValue pour l'afficher sur la carte de relance.
- Tests : `backend/tests/test_etv_client.py`.

## 7. Flux de donnees

### Comptant proposé par défaut (subvention gouvernementale)

`frontend/utils/defaultCashDown.ts` tient une petite table de règles datées : marque, début du nom de modèle, montant taxes incluses, dernier jour (`until`). En choisissant un véhicule (`selectProgram`), le champ « Comptant (tx inclus) » reçoit le montant de la règle en vigueur ; une note verte sous le champ dit d'où il vient. Le vendeur peut le changer. Si on passe à un véhicule sans règle, un montant que nous avions proposé est retiré (la subvention ne suit pas le client), un montant tapé à la main reste. Passé la date, la règle ne s'applique plus, sans intervention.

Règle en place : Fiat 500 (tous les modèles « 500… »), 7 000 $ taxes incluses, jusqu'au 31 décembre 2026. Tests : `frontend/tests/defaultCashDown.test.ts`.

### Flux d'un calcul de financement
```
1. L'utilisateur selectionne un vehicule dans le frontend
   │
2. Le frontend appelle GET /api/programs
   │
3. Le backend retourne les programmes tries par sort_order
   │
4. L'utilisateur entre un prix et choisit un terme
   │
5. Le frontend appelle POST /api/calculate avec le program_id et le prix
   │
6. Le backend calcule les paiements Option 1 et Option 2
   │
7. Le frontend affiche les resultats avec la comparaison
   │
8. L'utilisateur peut envoyer par email (POST /api/email/send)
   ou creer une soumission CRM (POST /api/submissions)
```

### Transfert du CRM d'un conseiller qui part (30 nov. 2026)
`POST /api/etv/transfer`, appele par eTradeValue seulement (signature `CALCAUTO_LINK_SECRET` sur l'heure et le corps).
`services/etv_transfer.py` : contacts, soumissions (avec leurs rappels) et offres changent de proprietaire, avec
`transferred_from`. Rien n'est efface. Les dossiers d'evaluation d'un autre conseiller ne suivent pas. Un compte
personnel relie suit, sauf admin, demo ou autre concession. Ses sessions CalcAuto sont fermees s'il est desactive.

### Page « Loans » d'eTradeValue : meilleure location par stock (18 dec. 2026, demande de Daniel)

- **Rabais de la concession** (21 déc. 2026, règle de Daniel) : `rabais_concession` (lu par eTradeValue sur le site,
  rabais du fabricant exclus) est appliqué avant taxes, en plus du lease cash : `loans.site_rebate`. Le résiduel
  reste sur le plein prix. Dans le calculateur, choisir un véhicule neuf remplit la case « Rabais concess. »
  (financement et location, modifiable) : `frontend/utils/dealerRebate.ts`. Vide ou 0 = rien ne change.
  **Page Loans** (`loans.dealer_rebate_plan`) : taux standard seulement au programme = compté d'office ; dès qu'un taux
  réduit existe, `possibilities` porte chaque possibilité déjà calculée (`std+`, `alt`, `alt+`, avec et sans la fidélité)
  et l'admin coche la bonne ; sans choix, le rabais n'est pas compté. Le choix est gardé dans `loans_settings.choices`
  (action `choice`) par stock et par mois de programme, et tombe si le montant change. La fidélité n'est pas gardée ; elle
  se coche pour chaque produit où le PDF l'offre, même sans rabais de la concession.
  Un véhicule sans prix n'affiche aucun paiement.
  **Calculateur** : jamais avec le taux réduit en location (`rebateForRate`).
- **Écran d'import : bonis visibles** (21 déc. 2026) : `auto_detect_pages` rend aussi `other_sections` (bonis, fidélité, règles,
  lues à chaque import) ; l'aperçu résume les bonis trouvés (`frontend/utils/importBonuses.ts`, FR/EN) avant la sauvegarde.
- **Numéros à donner** (22 déc. 2026) : un camion dans la cour que le site n'affiche pas encore n'a que la fiche
  « DC-<8 derniers du NIV> ». Dans Inventaire, le bouton « Numéros à donner / Numbers to assign » (administrateur ou
  directeur de la concession seulement) liste ces véhicules, en stock d'abord, et laisse taper le numéro de stock une fois
  (`GET`/`PUT /api/inventory/shared/stock-numbers`, Mongo `stock_numbers`). `services/stock_numbers.py` nettoie le numéro
  et refuse un numéro déjà porté par un autre véhicule ; `_add_dealerconnect` le pose sur la fiche (`stock_pending` faux,
  `stock_assigned` vrai), donc l'inventaire, le calculateur et Loans le cherchent par ce numéro. Quand le site affiche le
  véhicule, sa fiche remplace la fiche DealerConnect comme avant. Un numéro vide retire la saisie.
  Les deux Inventaires communiquent : eTradeValue lit et écrit la même liste par `POST /api/etv/stock-numbers`
  (signature `stocknum:` avec `CALCAUTO_LINK_SECRET`, `services/etv_stock_numbers.py`, saisie par le directeur ou l'admin seulement ; depuis le 30 déc., un numéro donné ou retiré relance seul le calcul de Loans (`_recalculer_loans`), et la fiche hors site affiche le PDSF de sa facture (`msrp` = `pdsf` dans `dealerconnect_inventory.cards`) ; depuis le 30 déc., la liste est aussi lue par le conseiller, car elle remplit l'Inventaire d'eTradeValue ;
  `stock_number_rows` et `assign_stock_number` de `routers/inventory.py` servent les deux côtés).
- **Commandé pour** (22 déc. 2026) : la liste DealerConnect peut porter `ordered_for`, le nom du client inscrit sur le
  véhicule. Il est gardé dans `dealerconnect_vehicles`, recopié sur la fiche (`dealerconnect_inventory.cards` et `attach`) et
  affiché « Commandé pour : … / Ordered for: … » (`utils/vehicleCard.orderedForLabel`). Il ne retire jamais le véhicule de
  l'inventaire ni de Loans : la vente tombe souvent (règle de Daniel du 18 déc., redite le 22). Visible du personnel connecté seulement.
- **Programme manquant** (21 déc. 2026) : le code de la facture DealerConnect (`invoice_code`) passe avant celui du site ; le moteur des Ram 2500 à 5500 est lu au 8e caractère du NIV (L diesel, J essence :
  `program_matching.heavy_ram_engine`), ce qui départage les lignes Gas et Diesel. Plusieurs lignes possibles au même résultat
  (Compass North, avec ou sans Altitude) = calcul montré ; résultats différents = lignes nommées, rien de choisi. Ram 2500/3500 :
  résiduel du bon camion ; cabine, boîte et traction du code de la facture (`loans.hd_body_from_code`), sinon du NIV décodé
  (`loans.hd_residual_body`).
- **Subvention d'office** (18 déc. 2026) : `loans.DEFAULT_RULES` ajoute la subvention gouvernementale de 7 000 $ (après taxes) aux Fiat 500e, comme la feuille de décembre ; une « subvention » enregistrée dans les rabais ajoutés pour la même marque et le même modèle la remplace ou la désactive (jamais comptée deux fois).
- **Détail du loan** (18 déc. 2026) : chaque ligne porte `details` (prix, rabais avant taxes, frais, taxe de luxe, lease cash, coût capitalisé, rabais après taxes, coût net, résiduel en % et en $, taux, terme, km, mensuel, aux 2 semaines, semaine) : `services/loans.lease_breakdown`, même formule que `weekly_payment`.
- **Vrais noms et numéros de programme** (22 déc. 2026, Daniel : « pas des noms universels ») : `landscape_reader._money_columns` lit le numéro écrit au-dessus de chaque colonne de montants (« 262QLB », « 261QLB », « 26AQLB ») ; `parse_sci_lease` l'inscrit sur chaque ligne de taux (`lease_cash_program`, `standard_rate_lease_cash_program`, `alt_lease_cash_program` = `{code, name}`). La page Loans nomme chaque rabais par son programme (`loans.program_label`), le boni par `bonus_cash_program` du programme ou de la ligne de taux, et `details` porte `lease_cash_lines`, `before_tax_lines`, `after_tax_lines` (nom + montant). Un dépôt fait avant ce changement garde les noms généraux jusqu'au prochain dépôt du PDF. Un rabais du PDF resté sans numéro est listé dans `details.without_code` (la carte Loans l'affiche) ; un rabais ajouté par l'admin ou le rabais de la concession n'en a pas et n'y figure jamais. **Calculateur** : `leaseCashLabel` et `standardRateCashLabel` (`frontend/utils/leaseCalculator.ts`) écrivent « Lease Cash — 262QLB » sur les cartes de location, la meilleure option et l'impression ; le « 261QLB » figé dans l'écran est retiré (le numéro vient du PDF du mois). Test sur les vrais PDF : `test_chaque_rabais_de_location_a_son_numero_de_programme` (mars, avril, septembre, novembre 2026 : tout nommé).
- **Primes de décembre 2026** : `bonus_cash` = prime 2618 offerte à tous (« Holiday »), lue sur sa page de règles quand la
  case du tableau en porte deux (`attach_bonus_for_everyone`). Sous condition, donc à cocher et jamais d'office :
  fidélité 2646 (client) et certificat 2634 (Ram 1500 Sport ou Rebel en cuir, NIV sur la liste du concessionnaire).

`POST /api/etv/loans {action, dealer, username, brands, rules}`, appele par eTradeValue seulement (signature
`CALCAUTO_LINK_SECRET`, prefixe `loans:` sur l'heure et le corps). eTradeValue a deja verifie que la personne
est admin de cette concession. Actions : `get` (dernier calcul garde, recalcul lance s'il est du), `refresh`
(« Recalculer maintenant »), `rules` (rabais ajoutes par l'admin, ex. subvention gouvernementale 7 000 $ sur
la Fiat 500e, puis recalcul). Rien n'est envoye a personne.
- **Calcul** (`services/loans.py`, pur) : pour chaque vehicule neuf disponible que l'ecran Inventaire montre
  a ce compte (`routers/inventory.inventory_for`, commandes DealerConnect comprises), la location la moins
  chere sur 12 000 / 18 000 / 24 000 km, chaque terme du guide residuel, taux alternatif ou standard
  (standard = lease cash + lease cash du taux standard). Frais 259,95 $ ; taxe de luxe capitalisee comme
  TAQ (base + 77,65 $ ; jamais sur Ram 2500 a 5500 ni chassis-cabine). Les rabais du programme sont appliques
  selon leurs criteres (type de vente L, mots « excluding » de la condition) ; le boni de fidelite
  (clients admissibles, ex. 2646N1) n'est JAMAIS inclus : il est montre a part avec le paiement qu'il
  donnerait. Chaque rabais inclus a sa ligne ; l'autre option (alt/std) et le paiement sans bonis sont donnes.
  Ram 1500 avec 29Q / ESD / 6,2 L = programme TRX ; 22Y (Hurricane HO) reste RHO.
- **Choix des fiches** (`services/lease_lookup.py`) : copie Python de `frontend/utils/leaseCalculator.ts`
  (ligne de taux, ligne residuelle P0 a P10, ajustement km) ; verifiee le 18 dec. sur les 64 programmes de
  decembre : memes lignes que le calculateur.
- **Mis de cote** : une fiche entree a la main, absente du site et de DealerConnect, de plus de 45 jours.
- **Quand** (`services/etv_loans.py`) : `due_reason` = chaque jour (prix et rabais du site), 1 jour apres le dernier depot de PDF (programmes du
  mois ou guide SCI : `data_files` `sci_*`) et le 17 du mois apres 6 h (Montreal). Boucle du serveur toutes
  les 30 min (`etv_loans.watch`, lancee au demarrage) ; si le serveur dormait, la prochaine ouverture de la
  page lance le calcul manque. Resultat garde par concession dans `loans_snapshots` ; reglages (compte qui
  a ouvert la page, marques, rabais ajoutes) dans `loans_settings`.
- **Factures lues aussi par le calcul du jour** (28 déc. 2026, stock 47038) : le calcul sans personne (`etv_loans._user_for`) porte toujours un nom de compte (celui qui a ouvert la page, sinon `admin`), sinon `invoice_costs.invoices` était refusé sans bruit. Un véhicule de DealerConnect pas encore sur le site (numéro de stock tapé à la main) part donc du PDSF de sa facture ; le rabais de la concession reste à 0 tant que le site ne l'affiche pas. eTradeValue revérifie le compte.
- **Jumelage numéro de stock et NIV stable** (28 déc. 2026, Daniel) : `stock_numbers.apply` retrouve le numéro tapé par le NIV exact, sinon par ses 8 derniers caractères quand une seule saisie finit ainsi (NIV mal lu dans la liste puis corrigé par la facture) ; `stock_numbers.without_taken` retire la fiche DealerConnect dont le numéro tapé est maintenant porté par une fiche du site, donc jamais deux fiches du même numéro. La saisie reste dans `stock_numbers` (par NIV) tant qu'on ne l'efface pas ; le site fait toujours foi dès qu'il affiche le véhicule. Essai : `test_le_jumelage_numero_de_stock_et_niv_reste_stable`.
- **Essais** : `tests/test_loans.py`.

### Vue « Mon equipe » d'eTradeValue : lecture des calculs d'une concession (3 dec. 2026)
`POST /api/etv/team-crm {dealer}`, appele par eTradeValue seulement (signature `CALCAUTO_LINK_SECRET`,
prefixe `team:` sur l'heure et le corps ; une signature de transfert est refusee ici). eTradeValue a deja
verifie que la personne est directeur ou admin de cette concession. `services/etv_team.py` LIT seulement :
comptes `dealer_slug` = cette concession (jamais la demo, un autre admin ni une autre concession),
leurs soumissions (client, telephone, courriel, vehicule, prix, paiement, statut, date, rappel) et leurs
contacts (avec `etv_eval_id`), les plus recents d'abord, 2000 au plus chacun (`truncated`). Pas de
`calculator_state`, pas d'`owner_id`. eTradeValue jumelle ensuite avec les reprises (numero d'evaluation,
puis telephone, puis courriel). Essais : `tests/test_etv_team.py`.
Compte proprietaire (4 dec. 2026, demande de Daniel : ses calculs manquaient) : le compte `ADMIN_EMAIL` compte
comme un vendeur de SA concession, la premiere de `CALCAUTO_ADMIN_DEALERS` (`owner_dealer()`), jamais d'une
autre. Son nom de vendeur : `etv_username` s'il est relie, sinon `admin` (le super-admin d'eTradeValue).
Un autre compte `is_admin` reste exclu.
Onglet « Relances » d'eTradeValue (4 dec. 2026) : la meme lecture sert aussi a la liste des relances d'un
conseiller ; eTradeValue ne lui montre que les siennes (filtre par `seller`), le directeur et l'admin voient
toute la concession. Ajouts : `notes` de chaque soumission et `followups` des contacts (relances d'evaluation
2-7-15 jours pas encore faites : `day`, `due`).

### Onglet « Relances » d'eTradeValue : « Fait » et « Plus tard » (4 dec. 2026)
`POST /api/etv/crm-action`, appele par eTradeValue seulement (signature `CALCAUTO_LINK_SECRET`, prefixe `crm:`).
Corps : `dealer`, `actor` (nom eTradeValue), `scope` (`seller` ou `manager`), `kind` (`submission` ou `followup`),
`id`, `day` (relance d'evaluation), `action` (`done` ou `snooze`), `until` (Plus tard), `note` (500 car. max).
`services/etv_crm.py` reverifie tout : la relance appartient a un vendeur de CETTE concession (memes regles que
« Mon equipe ») ; un conseiller (`seller`) ne touche que les siennes, sinon 404. « Fait » suit la regle de
`PUT /submissions/{id}/done` (suite 2-7-30 jours, double clic ignore) ; « Plus tard » deplace seulement la date
(entre maintenant et un an). Une note s'ajoute a la fin des notes, datee et signee, sans effacer les anciennes.
Rien n'est envoye au client. Essais : `tests/test_etv_crm.py`.

**Note au dossier d'une reprise (16 dec. 2026).** Regle de Daniel : chaque client passe par une reprise est
visible au CRM des la reprise ; seules les alertes (2, 7, 15 jours) sont programmees. Avant, une relance
d'evaluation ne gardait aucune note (seuls les calculs en avaient).
- Action `note` de `POST /api/etv/crm-action` : ajoute la note sans toucher a la relance (note obligatoire,
  sinon 400). Sur une relance d'evaluation (`followup`), « Fait » et « Plus tard » acceptent aussi une note.
- `PUT /api/etv/dossiers/{eval_id}/note` (`{note}`) : depuis l'ecran Clients de CalcAuto, sur le dossier du
  compte connecte seulement (404 sinon). Signee du nom eTradeValue du compte.
- `etv_crm.note_contact` ecrit la note dans `contacts.notes` de TOUTES les copies de la reprise dans la meme
  concession (`etv_eval_id` + `dealer_slug`) : conseiller, directeur et admin voient la meme note. La recopie
  des dossiers (`etv_sync`) ne touche jamais `notes`. 4000 derniers caracteres gardes (`with_note`).
- Lu par : `GET /contacts` (`notes`), `GET /etv/followups` (`notes`), `etv_team.team_crm` (contacts, `notes`).
- Ecran Clients : dans la boite « Evaluation eTradeValue », les 3 dernieres notes, un champ « Ajouter une note
  au dossier » et le bouton « Ajouter la note » ; la derniere note s'affiche aussi sous la relance.
- Essais : `tests/test_etv_crm.py`, `tests/test_etv_dossier_note.py`, `tests/test_etv_team.py`.

### Flux d'une soumission envoyee par courriel vers le CRM

```
Ecran (fenetre « courriel ») : nom, telephone et courriel du client requis
  -> POST /api/send-calculation-email
  -> GET  /api/contacts                 (fiches du conseiller)
  -> rapprochement : frontend/utils/contactMatch.ts
       courriel identique, sinon telephone identique (chiffres seulement),
       sinon meme nom si rien ne le contredit ; un nom vide ne rapproche jamais.
  -> fiche retrouvee : PUT /api/contacts/{id}  (corps JSON ; coordonnees nouvelles,
       un vrai nom deja au CRM n'est jamais remplace)
     aucune fiche   : POST /api/contacts
  -> POST /api/submissions              (option reellement choisie, suivis 2, 7, 30 jours)
```

Les dossiers d'eTradeValue (reprise, prix du directeur `prix_reprise`, montant du
`paiement_restant`) arrivent par `POST /api/etv/sync`, qui lit
`kenbot-dashboard-api /api/calcauto/dossiers` a chaque ouverture du CRM.

### Courriel de soumission et vehicule echange

`services/quote_email.py` batit le courriel (fonctions pures, tableaux et styles en ligne, tout
est echappe) ; logo `backend/assets/etradevalue.jpg` joint (CID) ; concession, conseiller et
telephone du compte eTradeValue ; en-tete : logo de la concession, photo, telephone et courriel du conseiller (portes par le billet). L'echange (marque, modele, serie, couleur, km, valeur, solde)
vient de l'evaluation (`trade` du contact) : `frontend/utils/tradeVehicle.ts` l'affiche dans le
calcul, le texto, la feuille imprimee et le courriel, seulement si la soumission porte le nom du
client de l'evaluation. Le Window Sticker va au client ; la facture DealerConnect (coutant),
jamais : verrouille par `tests/test_courriel_soumission.py`.

**Montants annonces avant taxes (2 dec. 2026).** A l'ecran du calcul (cartes de financement et de location, « Location vs Financement », grille
d'analyse, meilleur choix) et dans toutes les formes de soumission (feuille
imprimee, PDF joint, image de secours, texto, courriel), le versement ecrit en gros est avant taxes,
au financement comme a la location ; « Taxes incluses : X $ » suit juste dessous. Financement :
`frontend/utils/taxSplit.ts` (versement x (capital - taxes) / capital, exact car le versement est
proportionnel au capital) ; le courriel refait le meme calcul avec `option1_taxes` / `option2_taxes`
et, sans ces champs, reste comme avant. Le PDF joint reprend les deux pages de la feuille (page 2 :
description du Window Sticker) grace a `jpegsToLetterPdf` ; depuis le 18 nov. il n'en joignait qu'une.

### Inscription libre : pas d'inventaire de Kennebec (lot 1 « fuites », 7 déc. 2026)

- Avant : `POST /api/auth/register` est ouvert à tous, le compte créé n'a pas de `dealer_slug`, et « pas de concession » valait Kennebec dans `services/etv_link.sees_shared_inventory`. N'importe qui voyait donc tout l'inventaire partagé de Kennebec et la liste DealerConnect (les coûtants restaient cachés).
- Maintenant : l'inscription pose `self_registered: true` sur le compte. Un compte ainsi marqué et sans concession ne voit que ses propres véhicules. Relié à Kennebec par eTradeValue (`dealer_slug = kennebec`), il retrouve l'inventaire partagé.
- Inchangé : les anciens comptes sans concession et le compte Démo gardent l'inventaire partagé (ils n'ont pas la marque). À revoir avec Daniel : la liste de ces anciens comptes.
- Reste pour le lot 2 : les clients et soumissions portent seulement `owner_id` (pas de concession), les options sont rangées par numéro de stock seul, un admin de Kennebec est admin de tout, les frais de dossier sont ceux de Kennebec partout.
- Test : `backend/tests/test_lot1_compte_sans_concession.py`.

### Flux de la liste DealerConnect vers les fiches d'inventaire

Le site de la concession ne montre un vehicule qu'une fois mis en vente. DealerConnect
liste aussi ceux qui viennent d'arriver, ceux en route et ceux en usine.

```
Mac (releve DealerConnect : niv-valides-dealerconnect.csv -> liste_dealerconnect.py)
  |  POST /api/inventory/shared/dealerconnect?dry_run=   (cle de veille ou administrateur)
  v
routers/inventory.py -> services/dealerconnect_inventory.py
  |  tout ou rien : NIV (17 + chiffre de controle), forme du code, statut, couleur ;
  |  moins de 20 vehicules = lecture ratee, rien n'est remplace
  v
Mongo `dealerconnect_vehicles` (la liste remplace la precedente)
  v
GET /api/inventory  (seulement pour la concession qui voit l'inventaire partage)
  - fiche deja a l'inventaire, meme NIV : recoit `dc_stage`, `dc_status`, `paint_name`,
    et la couleur ou le code s'ils manquaient
  - NIV jamais vu dans `inventory` : nouvelle fiche, `stock_no` = `DC-<8 derniers>`,
    `stock_pending: true`, sans prix (PDSF a saisir)
  - NIV deja vu puis sorti du site (vendu) : aucune fiche, il ne revient pas
```

Etapes (`stage`) tirees du statut de commande : `KZX` = en stock ; autres `KZ…` et `J…` =
en route ; `D` a `I` = en construction ; `B`, `C` = commande ; tout autre code = inconnu
(affiche tel quel). L'ecran (`frontend/utils/vehicleCard.ts`) affiche l'etape et la
couleur sur la fiche, et « Stock a venir » a la place du repere `DC-…`, qui n'est jamais
imprime sur une soumission.

**Logo de la concession sur la feuille imprimee (8 dec. 2026).** `frontend/utils/printBranding.ts`
demande la fiche publique a eTradeValue par `/api/public/dealers/resolve?slug=<concession du compte>`.
Le parametre s'appelait `dealer` : eTradeValue l'ignorait et rendait sa concession d'origine, donc
aucun logo hors de celle-ci. Les logos sont heberges par eTradeValue (`/dealers/<slug>.png`), plus
sur le site de chaque concession.

**Compteurs de l'onglet Inventaire (8 dec. 2026).** `GET /api/inventory/stats/summary`
(`_inventory_stats` dans `backend/routers/inventory.py`) compte les memes vehicules que la liste :
pour une autre concession que Kennebec, il ajoute son inventaire lu dans eTradeValue
(`_add_site_inventory`). Avant, les compteurs ne lisaient que la base de CalcAuto et restaient a
zero au-dessus d'une liste pleine. Test : `tests/test_lot3_inventaire_source_unique.py`.

Regle « le site donne le numero de stock » : chaque nuit (3 h 30 UTC), la tache
`kenbot-inventory-sync-daily` de Kenbot relit le site de la concession et recopie chaque
vehicule (NIV + numero de stock) dans `inventory`. Des qu'un NIV de la liste DealerConnect
s'y trouve, la fiche « Stock a venir » disparait et la fiche du site, avec son vrai numero
de stock, la remplace en gardant l'etape et la couleur. Aucune ecriture de correction :
le rapprochement se fait par NIV a chaque lecture de l'inventaire. Verrouille par
`test_des_que_le_site_affiche_le_vehicule_sa_fiche_prend_le_numero_de_stock`.
Limite : un vehicule mis sur le site le jour n'est rapproche qu'apres la recopie de nuit,
ou apres une recopie lancee a la main dans Kenbot (« Inventaire unifie »).

Recherche directe : en haut du calculateur, un champ cherche dans tout l'inventaire charge
(neuf et occasion) par numero de stock, fin du NIV ou mots du modele
(`searchInventory` dans `frontend/utils/vehicleCard.ts`) et ouvre le calcul sur le vehicule
choisi, avec son programme. Aucun appel serveur de plus.

Limites connues : le numero de stock et le prix n'existent pas dans DealerConnect ;
l'envoi de la liste se fait encore a la main depuis le Mac (pas de releve automatique) ;
le remplacement (suppression puis insertion) n'est pas une transaction.

### Flux de l'import de programmes
```
1. L'admin televerse un PDF (Retail ou Residuel)
   │
2. Le backend detecte automatiquement le type, le mois et l'annee
   │
3a. [PDF Retail] → Extraction async des programmes (Option 1/2, cash, taux SCI Lease)
   │  → Comparaison avec le mois precedent (ameliores/deteriores/nouveaux/retires)
   │  → Sauvegarde en MongoDB + fichiers JSON
   │  → Generation Excel + envoi email
   │
3b. [Guide Residuel] → Extraction des residuels par vehicule/trim/body
   │  → Detection de la plage effective (ex: "Mar 01 - Apr 30")
   │  → Sauvegarde pour TOUS les mois couverts
   │  → Extraction des ajustements KM (12k/18k)
   │  → Comparaison: ameliores vs deteriores vs nouveaux vs retires
   │  → Generation Excel + envoi email
   │
4. Le frontend affiche le rapport de comparaison detaille
```

### Flux d'authentification
```
1. L'utilisateur entre email + mot de passe
   │
2. POST /api/auth/login
   │
3. Le backend verifie les credentials et retourne un token
   │
4. Le token est stocke dans localStorage (web) ou AsyncStorage (mobile)
   │
5. Chaque requete suivante inclut le token dans le header Authorization
   │
6. Le backend verifie le token via get_current_user()
```

---

## 8. Maintenance et operations courantes

### Mettre a jour les programmes mensuels
1. Connectez-vous en tant qu'admin
2. Allez dans l'onglet **Admin** > **Import**
3. Televersez le nouveau PDF ou Excel des programmes
4. Validez et confirmez l'import

### Modifier l'ordre des vehicules
1. Connectez-vous en tant qu'admin
2. Allez dans l'onglet **Admin** > **Ordre vehicules**
3. Faites glisser-deposer les vehicules dans l'ordre souhaite
4. Sauvegardez (mot de passe admin requis)

### Ajouter un utilisateur
Les utilisateurs peuvent s'inscrire eux-memes via la page de connexion. L'admin peut ensuite bloquer/debloquer des utilisateurs depuis l'onglet Admin.

### Forcer un redeploiement
- **Backend (Render):** Allez sur le dashboard Render > votre service > cliquez "Manual Deploy"
- **Frontend (Vercel):** Allez sur le dashboard Vercel > votre projet > "Redeploy"

Ou simplement poussez un commit sur la branche `main` de GitHub.

### Surveiller les erreurs
- **Render:** Dashboard > Logs (en temps reel)
- **Vercel:** Dashboard > Deployments > Logs
- **MongoDB Atlas:** Dashboard > Monitoring

### Sauvegarder la base de donnees
Depuis MongoDB Atlas :
1. Allez dans votre cluster > **Collections**
2. Vous pouvez exporter des collections en JSON
3. Ou utilisez `mongodump` en ligne de commande :
```bash
mongodump --uri="mongodb+srv://user:pass@cluster.mongodb.net/calcauto_prod" --out=./backup
```

---

## 9. Depannage

### Le backend ne demarre pas sur Render
- Verifiez les logs dans le dashboard Render
- Assurez-vous que toutes les variables d'environnement sont configurees
- Verifiez que `MONGO_URL` est accessible (whitelist IP dans MongoDB Atlas)

### "CORS error" dans le navigateur
- Le CORS est configure pour accepter toutes les origines (`allow_origins=["*"]`)
- Si vous voyez une erreur CORS, c'est probablement que le backend n'est pas accessible
- Verifiez l'URL dans `vercel.json` > `rewrites`

### Les programmes ne s'affichent pas
- Verifiez que la base de donnees contient des programmes : `GET /api/programs`
- Si la reponse est vide, executez un import de programmes via l'interface admin

### Les emails ne sont pas envoyes
- Verifiez que `SMTP_EMAIL` et `SMTP_PASSWORD` sont correctement configures
- Le `SMTP_PASSWORD` doit etre un **mot de passe d'application** Google, pas votre mot de passe Gmail normal
- Activez la verification en 2 etapes dans votre compte Google, puis generez un mot de passe d'application

### MongoDB Atlas : whitelist des IP
Sur MongoDB Atlas, vous devez autoriser les IP de Render a se connecter :
1. Allez dans **Network Access** dans le dashboard Atlas
2. Ajoutez `0.0.0.0/0` pour autoriser toutes les IP (simple mais moins securise)
3. Ou ajoutez les IP statiques de Render (disponibles dans leur documentation)

### Le frontend affiche une page blanche
- Verifiez que le build a reussi sur Vercel (dashboard > derniere deploiement)
- Verifiez la console du navigateur (F12) pour les erreurs JavaScript
- Assurez-vous que `vercel.json` est correct et que la rewrite vers le backend fonctionne

---

## Annexe : Dependances principales

### Backend (Python)
| Package | Version | Usage |
|---------|---------|-------|
| fastapi | 0.110.1 | Framework web API |
| uvicorn | 0.25.0 | Serveur ASGI |
| motor | 3.3.1 | Driver MongoDB async |
| pymongo | 4.5.0 | Driver MongoDB |
| pydantic | 2.12.5 | Validation de donnees |
| openai | 1.99.9 | API OpenAI (OCR/IA) |
| openpyxl | 3.1.2 | Lecture/ecriture Excel |
| PyMuPDF | 1.27.1 | Conversion PDF en images |
| pdfplumber | 0.11.9 | Extraction texte PDF |
| pytesseract | 0.3.13 | OCR Tesseract |
| Pillow | 10.4.0 | Traitement d'images |
| opencv-python-headless | 4.10.0.84 | Vision par ordinateur |
| PyJWT | 2.8.0 | Tokens JWT |
| python-dotenv | 1.2.1 | Variables d'environnement |

### Frontend (JavaScript/TypeScript)
| Package | Version | Usage |
|---------|---------|-------|
| expo | 54.0.33 | Framework React Native/Web |
| react | 19.1.0 | Bibliotheque UI |
| react-native-web | 0.21.0 | React Native sur le web |
| axios | 1.13.4 | Requetes HTTP |
| zustand | 5.0.11 | Gestion d'etat |
| html2canvas | 1.4.1 | Screenshots pour SMS |
| expo-router | 6.0.22 | Routing (navigation) |
| expo-document-picker | 14.0.8 | Selection de fichiers |
| expo-file-system | 19.0.21 | Systeme de fichiers |

---

## Annexe : Comptes et acces

| Service | URL | Identifiants |
|---------|-----|-------------|
| Application (login) | *(votre URL Vercel)* | *(gestionnaire de mots de passe)* |
| Admin (import/gestion) | *(meme app, onglet Admin)* | *(gestionnaire de mots de passe)* |
| MongoDB Atlas | cloud.mongodb.com | *(votre compte)* |
| Render Dashboard | dashboard.render.com | *(votre compte GitHub)* |
| Vercel Dashboard | vercel.com/dashboard | *(votre compte GitHub)* |
| GitHub | github.com/Lianag2018 | *(votre compte)* |

---

## 10. CI/CD Pipeline

### GitHub Actions (`.github/workflows/ci-cd.yml`)

Le projet utilise GitHub Actions pour automatiser les tests et le deploiement.

#### Declenchement
- A chaque `push` sur `main`
- A chaque Pull Request vers `main`

#### Etapes du pipeline
```
1. Checkout du code
2. Installation Python 3.12
3. Installation des dependances (requirements.txt + pytest), les memes que le serveur
4. pytest tests/  -> TOUS les fichiers de test hors reseau
5. [Si tests OK, push sur main] Deploy Backend vers Render (deploy hook)
6. [Si tests OK, push sur main] Deploy Frontend vers Vercel (VERCEL_TOKEN)
```

Limite connue : Render deploie aussi tout seul a chaque commit sur `main`
(autoDeploy), donc meme si les tests echouent. A corriger : un seul declencheur,
apres les tests.

#### Secrets GitHub requis
| Secret | Description |
|--------|-------------|
| `RENDER_DEPLOY_HOOK_URL` | URL de deploy hook Render |
| `VERCEL_TOKEN` | Token API Vercel |
| `VERCEL_ORG_ID` | ID organisation Vercel |
| `VERCEL_PROJECT_ID` | ID projet Vercel |
| `CALCAUTO_TEST_PASSWORD` | Mot de passe du compte utilise par les tests d'integration |
| `CALCAUTO_ADMIN_PASSWORD` | Mot de passe admin (import) utilise par les tests d'integration |

Les tests lisent ces deux valeurs dans l'environnement (`os.environ`). Aucun mot de passe
n'est ecrit dans le code, les tests, les rapports ou la documentation. Le serveur, lui,
lit `ADMIN_PASSWORD` dans les variables de Render.

### Quatre portes fermees (27 novembre 2026)

Constat : quatre acces etaient ouverts en production.

| Porte | Avant | Maintenant |
|-------|-------|------------|
| `POST /api/auth/demo-login` | Session d'administrateur sans mot de passe ; l'appli s'y connectait toute seule | 410. L'appli montre l'ecran de connexion. Au demarrage, l'ancien compte demo perd ses droits et ses sessions (ses jetons n'expirent pas) |
| `POST/PUT/DELETE /api/programs`, `POST /api/seed` | Sans aucune session | `require_admin` |
| `/api/send-calculation-email`, `/api/send-import-report`, `/api/test-email` | Sans aucune session | Session exigee ; administrateur pour les deux dernieres |
| Mot de passe d'administrateur de secours | Ecrit dans `backend/database.py`, pre-rempli dans `frontend/app/import.tsx` | Retire partout. `ADMIN_PASSWORD` vide = aucune comparaison acceptee (`admin_password_matches`) |

**Compte d'essai `claude`** (`backend/services/test_account.py`) : il remplace la demo pour
les essais. Identifiant `claude` ou `claude@calcauto.ca` sur l'ecran de connexion ; mot de
passe = variable `CLAUDE_TEST_PASSWORD` de Render (16 caracteres au moins), jamais dans le
code ni dans la base. Sans la variable, le compte est ferme. Droits d'administrateur, comme
l'ancienne demo. L'adresse est reservee : l'inscription la refuse.

A faire par Daniel dans Render (service du serveur CalcAuto) :
- (1er dec. 2026) l'import des programmes ne demande plus de mot de passe : `require_owner` n'accepte que le compte du proprietaire (CalcAuto, ou administrateur eTradeValue de Kennebec). `ADMIN_PASSWORD` reste pour les anciens outils Admin ;
- (1er dec. 2026) apres un import (programmes PDF, Excel, taux SCI), les autres sessions sont fermees pour recharger les taux, mais celle du proprietaire reste ouverte (`sessions_a_fermer`) : sinon le guide residuel importe juste apres recevait « Token invalide » ;
- **changer** `ADMIN_PASSWORD` : l'ancienne valeur de secours reste lisible dans l'historique Git ;
- creer `CLAUDE_TEST_PASSWORD` pour ouvrir le compte d'essai.

Reste ouvert, note pour la suite : `/api/auth/register` accepte n'importe qui ; les jetons
n'expirent jamais ; les mots de passe sont haches en SHA-256 sans sel.

### Marge de profit (30 novembre 2026)

`services/invoice_costs.py` lit le coûtant des factures dans eTradeValue (`GET /api/calcauto/coutants`, lien signé) et remplit `net_cost` dans la réponse seulement, jamais dans Mongo : comptes de Kennebec reliés, conseiller compris. Règles dans `frontend/utils/profit.ts` : neuf au PDSF du site ; rabais Stellantis et frais de dossier exclus ; sans coûtant, aucun profit affiché. La marge du deal (`DealProfit.tsx`) est au bas du calculateur, fermée par défaut, jamais dans une soumission. Les fiches à venir restent celles de `dealerconnect_vehicles` (liste du 20 nov.) : la facture y ajoute le coûtant et le PDSF, corrige un NIV mal lu (mêmes 8 derniers) et fait avancer l'étape, jamais reculer. Un clic sur le numéro de stock (Inventaire) ouvre la facture PDF par `GET /api/inventory/facture/{vin}`. Dans l'Inventaire, le numéro de stock et le NIV ouvrent tous deux le PDF de la facture.

### Tests automatises

Le tri est ecrit dans `backend/tests/conftest.py`. Aucun fichier n'est ignore en silence.

| Famille | Fichiers | Quand |
|---------|----------|-------|
| Hors reseau | 21 (422 tests ; 17 sautes sans les PDF Stellantis) | A chaque commit et PR |
| Integration (appellent un serveur, ecrivent des donnees) | 28 | Seulement avec `CALCAUTO_INTEGRATION=1` et une adresse d'essai. Toute adresse de production est refusee. |
| Quarantaine (`xfail` strict, raison ecrite) | 0 | — |

- `test_tri_des_tests.py` echoue si un nouveau test reseau n'est pas classe.
- PDF Stellantis : fournis hors depot par `CALCAUTO_PROGRAM_PDF_DIR` et `CALCAUTO_RESIDUAL_PDF_DIR`.
- Lecteur de factures : les frais administratifs (4CP, 92HC1, 92HC2, 999) sont ecartes
  des options ; le transport (801) reste.
- Photographie de la production (reponses en lecture seule) : reference a reproduire
  a l'identique avant et apres toute refonte.
- A venir : contrat d'API, isolation entre concessions, calculs d'argent a la cent pres,
  fumee apres deploiement.

### Regles d'affichage partagees (30 novembre 2026)

`frontend/utils/display.ts`, teste par `frontend/tests/display.test.ts` :

- `formatMoney` : un montant n'a jamais une seule decimale (erreur vue : « 728,6 $/mois » dans Offres).
- `cleanModelLabel` : le nom du modele perd la note du programme (erreur vue :
  « Jeep Cherokee (excluding Base (KMJL74)) 2026 » dans l'historique). La donnee n'est pas changee.
- `parseServerDate` : le serveur enregistre `datetime.utcnow()` sans fuseau ; l'Admin le lisait
  comme une heure locale (derniere connexion affichee 5 h trop tard). On lit en heure universelle.
- `programYears` : l'onglet Ordre de l'Admin offre les annees des programmes charges
  (il etait fige a 2026 et 2025 pendant que le Calcul offrait 2027).
- Accents remis dans les textes de l'Admin et de l'import Excel.

---

*Document mis a jour le 30 novembre 2026 pour CalcAuto AiPro*

## Véhicule choisi → véhicule convoité dans eTradeValue (4 déc. 2026)

Demande de Daniel : quand le conseiller retourne dans CalcAuto et choisit un véhicule pour un dossier d'évaluation, la fiche eTradeValue doit suivre.

- Calculateur (`frontend/app/(tabs)/index.tsx`) : un dossier ouvert est retenu (`linkedDossier` : numéro de fiche, nom du client, véhicule déjà convoité). Choisir un autre véhicule de l'inventaire appelle `pairDesired` ; taper un autre nom de client détache le dossier (aucune autre fiche n'est touchée).
- Clients (`clients.tsx`) : le jumelage existant passe par la même route.
- Serveur (`routers/etv.py` `pair_desired_vehicle`) : garde le choix ici (`desired_local`) puis l'envoie à eTradeValue (`_push_desired`, au mieux : si eTradeValue ne répond pas, rien ne bloque). Un retrait (choix vide) reste local : CalcAuto n'efface jamais ce qui a été noté dans eTradeValue.
- Appel signé `desired_request` (`services/etv_link.py`) : la signature couvre concession, conseiller, rôle, fiche, véhicule, prix (`price_text`, dollars entiers) et description. eTradeValue : `PUT /api/calcauto/dossiers/{id}/desired`, mêmes droits que la liste des dossiers.
- Tests : `backend/tests/test_etv_desired_push.py`.

## Châssis-cabines Ram dans la ligne « Chassis Cab » — 7 décembre 2026

- `services/program_matching._is_chassis_cab` : un Ram 4500 ou 5500, un code de modèle DealerConnect DP… (4500/5500) ou DD… (3500 châssis), ou le mot « châssis » dans la description est rattaché à la ligne de programme « Chassis Cab ». Avant, le site disait « Ram 5500 Tradesman » et le modèle « 5500 » ne correspondait à aucune ligne : 0 en stock affiché.
- Un 3500 pickup (codes D2…, DJ…) reste dans la ligne « 2500/3500 ». Un châssis-cabine sort de toute ligne qui dit « excl Chassis Cab » (`evaluate_line`), sinon le 3500 châssis restait partagé entre « 2500/3500 » et « Chassis Cab ».
- Les 30 codes 2026 de `data/model_codes_by_year.json` (DD3L/DD8L 63-64-93, DP4L/DP9L/DP5L/DP0L 63-64-65-66-93-94) sont identiques à EZ Order le 7 déc. 2026.
- Configurations 2026 vues dans EZ Order : 3500 Chassis Cab, 4500 et 5500 en cabine simple et cabine d'équipe.
- Tests : `backend/tests/test_chassis_cab_matching.py`.

## Codes Ram 2027 vérifiés dans EZ Order — 7 décembre 2026

- EZ Order 2027 offre pour Ram : ProMaster Cargo Van, Cutaway, Window Van et les 1500 (Quad Cab, Sport Truck, RHO, Tungsten, 1500 Crew/Cab). Les 15 codes 1500 avaient déjà leur fiche 2027.
- Ajout dans `data/model_codes_by_year.json` (2027) des 16 codes ProMaster : cargo VF1L11-13, VF2L12/13/16, VF3L12/13/16/17/19 (repris de 2026), et nouveaux Cutaway VF3L32/34/35 et Window Van VF2L26, VF3L27 (inconnus de toutes les bases avant).
- Mega Cab 2026 (DJ7P81, DJ7M81, D28P81, D28M81) : identiques à EZ Order, rien à changer.
- Test : `test_ez_order_2027_ram_codes_dated` dans `backend/tests/test_chassis_cab_matching.py`.

### Autres marques 2027 dans EZ Order (même jour)

- Chrysler : Grand Caravan / Pacifica (RUCL53, RUCH53, RUFH53, RUFT53, RUFS53). Dodge : Charger Scat Pack (LBEP29, LBEP49), Durango (WDEH75, WDES75, WDEX75, WDEM75). Fiat : 500e (FGEP24). Jeep : Cherokee, Compass, Gladiator, Grand Cherokee (2 et 3 rangées), Grand Wagoneer, Grand Wagoneer L, Wrangler.
- Seul manque : les 6 codes Wrangler 2027 (JLJL72, JLJL74, JLJP74, JLJS72, JLJS74, JLJX74), repris de leur fiche 2026.
- LBEL29 / LBEL49 (Charger R/T) restent dans 2027 même si EZ Order ne les offre plus en commande : un véhicule déjà construit doit encore se décrire.
- Test : `test_ez_order_2027_other_brands_dated`.

### Toutes les marques 2026 dans EZ Order (même jour)

- Ram : les 88 codes 2026 (2500, 3500, Mega Cab, châssis-cabines 3500/4500/5500, ProMaster, 1500) ont été comparés. Les 30 châssis-cabines DD3/DD8, DP4/DP9, DP5/DP0 étaient déjà justes.
- Ajouts dans `data/model_codes_by_year.json` (2026) : Cutaway VF3L32/34/35 et Window Van VF2L26, VF3L27 (absents) ; VFLL16/17 décrits « EV Cargo Van » (ProMaster électrique).
- Corrections 2026 : WDEM75 = Durango SRT Hellcat (pas R/T), WDES75 = GT HEMI V8, LBEL29 = Charger R/T 2 portes, LBEL49 = Charger GT 4 portes, RUES53 = Pacifica Pinnacle hybride rechargeable (PHEV). RUCL53 reste Grand Caravan (marque Chrysler au Canada).
- Doute à valider : la fiche 2027 de LBEL49 dit R/T 4 portes alors qu'EZ Order 2026 le nomme GT 4 portes.
- Test : `test_ez_order_2026_all_brands`.

## Inventaire de la concession du compte — 7 décembre 2026

Règle de Daniel : jamais l'inventaire de Kennebec dans une autre concession, mais le sien à elle ;
marque hors Stellantis (Kia…) : usagés seulement, puisque les programmes neufs de CalcAuto sont ceux de Stellantis.

- Kennebec (et un compte sans concession) : inventaire partagé `SHARED_KENNEBEC`, inchangé.
- Autre concession reliée à eTradeValue : `services/etv_inventory.py` lit `GET /api/calcauto/inventaire`
  d'eTradeValue (même signature que les dossiers), gardé 10 minutes par concession. Une réponse d'une autre
  concession est refusée ; si eTradeValue ne répond pas, la dernière réponse connue sert, sinon rien.
- Ces fiches ne sont pas copiées dans Mongo : `owner_id` = `ETV:<concession>`, `read_only` (pas de statut, de
  modification ni de suppression ; ça se change sur le site). Une fiche entrée à la main ou par facture
  garde la priorité sur le même numéro de stock.
- `GET /api/inventory/source` : d'où vient la liste, date de la dernière lecture du site, `stale` après 36 h.
  L'écran Inventaire (`utils/inventorySource.ts`) garde la liste affichée et avertit « pas à jour ».
- Les statistiques du haut (`/inventory/stats/summary`) ne comptent encore que les fiches de Mongo.

## Lot 2 « base par concession » — 7 décembre 2026

Décision de Daniel : une seule base (MongoDB), filtrée par concession. Le lot 1 fermait les fuites ; le lot 2 fait porter sa concession à chaque fiche. Aucune concession n'est nommée dans ce code.

- **Étiquette** (`backend/services/dealer_stamp.py`) : `stamp(doc, user)` pose `dealer_slug` à la création d'un client (`/contacts`, `/contacts/bulk`, synchronisation eTradeValue), d'une soumission, d'une meilleure offre et d'un véhicule personnel (ajout à la main ou facture numérisée). Un compte sans concession n'étiquette rien ; le compte propriétaire sans concession compte pour la première de `CALCAUTO_ADMIN_DEALERS`.
- **Vues d'équipe** : `/submissions/team` (directeur), « Mon équipe » d'eTradeValue (`etv_team.team_crm`) et les relances faites depuis eTradeValue (`etv_crm.act`) écartent une fiche étiquetée pour une autre concession, même si son vendeur est aujourd'hui dans celle-ci (`in_dealer`). Une ancienne fiche sans étiquette suit son vendeur, comme avant.
- **Vues personnelles** : inchangées, par `owner_id`. Un compte appartient à une seule concession ; filtrer en plus par étiquette cacherait à quelqu'un ses propres clients si le nom de sa concession changeait.
- **Transfert entre conseillers** (`etv_transfer`) : les fiches et les offres déplacées reçoivent la concession du transfert.
- **Options de véhicule** (`vehicle_options`) : rangées par concession (`options_filter`, `options_scope`) et plus seulement par numéro de stock. Avant, deux concessions avec le même numéro de stock lisaient et effaçaient les options l'une de l'autre. Les options d'avant l'étiquette restent à l'inventaire commun. Supprimer une fiche personnelle n'efface plus les options de la fiche commune du même numéro. `/product-codes/{code}/financing` lit la session quand l'écran l'envoie (il l'envoie maintenant).
- **Onglet Admin** (`routers/admin.py`) : la liste des comptes, bloquer, débloquer et les statistiques sont limités à la concession de l'admin (`admin_dealer`). Seul le propriétaire (`is_import_owner`) voit toutes les concessions. Un compte d'une autre concession répond 404.
- **Frais par concession** (`backend/services/dealer_fees.py`, collection `dealer_settings`) : `GET /api/dealer/fees` donne les frais proposés au compte (dossier neuf, dossier occasion, RDPRM) ; `PUT /api/admin/dealer-fees/{concession}` les règle (un admin de concession : la sienne seulement ; le propriétaire : toutes). Sans réglage, les montants habituels (259,95 / 159,95 / 100) restent, donc rien ne change tant que personne n'en enregistre d'autres. L'écran (`frontend/utils/etvDossier.ts`, `applyDealerFees`) les lit à l'ouverture ; un montant entré à la main ou repris d'une soumission reste.
- **Rattrapage** : `backend/scripts/backfill_dealer_slug.py` étiquette les fiches d'avant. Sans `--apply`, il compte seulement. **Pas encore lancé en production** : il écrit dans la base, il faut le oui de Daniel.
- Tests : `backend/tests/test_lot2_base_par_concession.py` (11 cas, base simulée).

Ce que le lot 2 ne fait pas : `inventory_overrides` reste par numéro de stock (il ne sert qu'à l'inventaire commun, qui disparaît au lot 3) ; aucun écran pour régler les frais (la route existe, l'écran reste à faire) ; les droits d'admin restent réservés aux concessions de `CALCAUTO_ADMIN_DEALERS` ; les programmes par marque sont le lot 4.

## Lot 3 « une seule source d'inventaire » — 7 décembre 2026

But : toutes les concessions lisent leur inventaire au même endroit, eTradeValue, par la même route signée (`GET /api/calcauto/inventaire`). La première concession recevait le sien par une recopie à part : le serveur d'eTradeValue écrit directement dans la base de CalcAuto (collection `inventory`, propriétaire commun).

- **Interrupteur** : variable `CALCAUTO_SHARED_INVENTORY_SOURCE` sur le service CalcAuto. Absente (défaut) : rien ne change, la recopie sert. À `etradevalue` : l'inventaire commun est lu dans eTradeValue. **Fermé en production tant que Daniel n'a pas dit oui.**
- **Lecture** (`services/etv_inventory.py` : `shared_from_site`, `to_shared`, `last_known` ; `routers/inventory.py` : `_shared_site_rows`, `_swap_shared`, `_shared_one`, `_by_stock`) : les fiches lues gardent le propriétaire commun, donc les corrections de code (`inventory_overrides`), la liste DealerConnect, les coûtants et le jumelage des programmes marchent comme avant. Liste, fiche, statistiques, codes d'une ligne de programme, suggestions de code et correction d'une fiche passent tous par là.
- **Garde-fous** : eTradeValue muet, réponse vide ou réponse d'une autre concession = la recopie reste affichée. Un compte d'une autre concession ne reçoit jamais l'inventaire commun. Un ancien compte non relié à eTradeValue ne peut pas signer d'appel : il suit la dernière lecture faite par un compte relié (gardée 10 minutes en mémoire), sinon la recopie.
- **Vérifier avant d'ouvrir** : `GET /api/inventory/source/compare` (admin relié à la concession de l'inventaire commun) donne les écarts entre la recopie et eTradeValue : véhicules d'un seul côté, différences de prix, PDSF, année, type, code et NIV. Ne change rien.
- **Reste à faire après l'ouverture** : arrêter la recopie dans eTradeValue (`server_inventaire.py`, étape « MongoDB CalcAuto ») seulement quand tous les comptes de la première concession sont reliés ; les photos ne sont pas dans la réponse (l'écran ne s'en sert pas).
- À fusionner après la PR d'eTradeValue du même lot (sinon la route ne donne rien pour la première concession : la recopie reste, rien ne casse).
- Tests : `backend/tests/test_lot3_inventaire_source_unique.py` (8 cas).

## Super-admin de la plateforme — 7 décembre 2026

- Demande de Daniel : être super-admin dans CalcAuto aussi. Le billet signé d'eTradeValue porte `super` pour le super-admin de la plateforme ; CalcAuto le garde dans `etv_super`, reposé à chaque entrée (un billet sans la marque retire le droit).
- `etv_link.is_platform_super(user)` : admin, import des programmes (`is_import_owner`) et onglet Admin sur toutes les concessions (`admin_dealer`), quelle que soit la concession où il travaille. Ce qu'il crée reste étiqueté à cette concession, et il y voit l'inventaire de cette concession.
- Un admin ordinaire d'une concession, un compte bloqué ou un billet falsifié n'y gagnent rien.
- Tests : `backend/tests/test_super_admin_plateforme.py`.

## Lot 4 — programmes selon la marque de la concession — 7 décembre 2026

- Le billet signé d'eTradeValue porte `brands` ; CalcAuto le garde dans `etv_brands`, reposé à chaque entrée.
- `services/program_brands.py` : `brand_query(user)` donne le filtre Mongo des programmes du compte. `GET /api/programs` et `GET /api/periods` l'appliquent quand l'appel porte une session ; la période « la plus récente » est alors celle des marques du compte.
- Rien n'est filtré quand les marques sont inconnues (ancien compte, billet d'avant le lot 4) ni pour un appel sans session (écrans de gestion et d'import, qui montrent tout).
- Écran du calculateur (`frontend/app/(tabs)/index.tsx`) : envoie la session ; une concession dont les programmes ne sont pas encore importés lit « Les programmes Kia ne sont pas encore dans CalcAuto » (`frontend/utils/programBrands.ts`), ses usagés se calculent quand même.
- Pour servir une autre marque : importer ses programmes avec `brand` = le nom de la marque. Les tableaux de location (SCI, TAQ) restent ceux de Stellantis ; ceux de Kia ou BMW restent à trouver.
- Tests : `backend/tests/test_lot4_programmes_par_marque.py`, `frontend/tests/programBrands.test.ts`.

## Entrée avec le compte eTradeValue sur l'écran de connexion (8 déc. 2026)

CalcAuto est aussi servi sous `calcauto.etradevalue.ca` (même projet Vercel que
`calcauto-final.vercel.app` ; CNAME `calcauto` et TXT `_vercel` chez Porkbun).

Ouvert directement, en pleine page dans un navigateur, l'écran de connexion
(`frontend/app/login.tsx`) offre d'abord « Entrer avec mon compte eTradeValue » :
le même compte que le Bureau web et l'application. Le bouton mène au lien direct
d'eTradeValue (`…/?tab=calculateur&ouvrir=1`, `frontend/utils/etvEntry.ts`) ; la
personne s'y connecte au besoin et eTradeValue rouvre CalcAuto avec un billet signé
(`/api/auth/etv-login`). CalcAuto ne reçoit jamais ce mot de passe.

- Adresse d'eTradeValue : `EXPO_PUBLIC_ETV_APP_URL` (défaut `https://app.etradevalue.ca`).
- Pas de bouton dans le cadre d'eTradeValue ni dans l'application : on y arrive déjà par billet.
- La connexion par courriel (anciens comptes CalcAuto) reste en dessous, inchangée.

## Inscription libre fermée (8 déc. 2026)

Règle de Daniel : pas de compte de concession, pas d'inscription. `POST /api/auth/register`
répond 410 pour tout le monde et l'écran de connexion n'offre plus « S'inscrire ».
Un compte CalcAuto naît seulement par le billet d'eTradeValue (`/api/auth/etv-login`),
donc d'un conseiller, d'un directeur ou d'un admin créé par sa concession.

- Les comptes déjà créés par inscription libre (`self_registered`) ne sont ni effacés ni
  bloqués : ils se connectent encore par courriel, sans inventaire partagé ni concession.
- Tests : `backend/tests/test_portes_fermees.py` (410, et plus aucun écran n'appelle l'inscription).

## Fiche CRM créée dès la reprise, sans ouvrir CalcAuto (8 déc. 2026)

Signalé par Daniel : la reprise de William, faite dans eTradeValue, n'avait pas de fiche CRM ici.
**Cause** : la recopie des dossiers (`POST /api/etv/sync`) n'était lancée que par l'écran, donc seulement
quand le conseiller ouvrait lui-même CalcAuto ; avant cela, ni fiche ni relances (2, 7, 15 jours).

`POST /api/etv/sync-dealer {dealer}` (`dealer` vide = toutes), appelé par eTradeValue seulement
(signature `CALCAUTO_LINK_SECRET`, préfixe `sync:` sur l'heure et le corps ; une signature d'équipe ou de
transfert est refusée ici). eTradeValue l'appelle dès qu'une reprise est créée, puis toutes les 30 minutes.
`services/etv_sync.py` :
- `linked_users` : les comptes reliés et actifs de la concession (conseiller, directeur, admin), jamais la
  démo ni un compte bloqué ;
- pour chacun, ses dossiers sont relus dans eTradeValue par la route signée habituelle (qui revérifie le
  compte et sa concession), puis recopiés par `apply_dossiers` — la même fonction que `POST /api/etv/sync` ;
- relances posées une seule fois, pour le conseiller de la reprise ; une relance déjà faite reste faite ;
- une seule recopie à la fois (`Pending`) ; la route répond tout de suite et le travail se fait ensuite ;
- un compte refusé par eTradeValue n'arrête pas les autres. Rien n'est envoyé au client.

Tests : `backend/tests/test_etv_sync.py` (6).

## Ouvrir un calcul par lien depuis les Relances d'eTradeValue (7 déc. 2026)

- La carte Relance d'eTradeValue ouvre `calcauto-final.vercel.app/#etv=<billet>&soumission=<id>`.
- `contexts/AuthContext.tsx` (`loginWithEtvTicket`) échange le billet, puis appelle
  `GET /api/submissions/{id}/open` et dépose l'état du calcul sous `calcauto_restore_state`.
  Le calculateur (`app/(tabs)/index.tsx`, `checkForRestore`) l'ouvre prérempli, comme le bouton « Ouvrir » de la fiche client.
- `utils/openSubmission.ts` construit cet état (complet, ou partiel pour un ancien calcul) ; partagé avec `clients.tsx`.
- `services/open_submission.py` : le conseiller ouvre ses calculs ; le directeur ou l'administrateur
  ouvre ceux de son équipe ; jamais un calcul d'une autre concession (404).

## Taxe de luxe fédérale et code de modèle déduit (18 déc. 2026)

Comparaison avec TAQ Auto (Location SCI) sur tout l'inventaire neuf : deux écarts corrigés.

**Taxe de luxe.** CalcAuto ne la comptait nulle part : les paiements des véhicules de plus de 100 000 $
(Ram 1500 Limited et RHO, Grand Wagoneer, Wrangler 392) étaient trop bas (ex. 23,59 $ par semaine sur un 1500 RHO).
- `frontend/utils/luxuryTax.ts` : `computeLuxuryTax(prix)` = le moins élevé de 10 % du prix et de 20 % de l'excédent
  sur 100 000 $ ; `isLuxuryTaxExempt(...)` : Ram 2500, 3500, 4500, 5500 et châssis-cabines exemptés (règle de Daniel).
- Location (`utils/leaseCalculator.ts`) : `luxuryTaxApplies` dans `LeaseInputs` ; la taxe est calculée sur
  prix + accessoires − rabais concess. + frais de dossier − lease cash, puis capitalisée (`computeCapCost`),
  comme TAQ. Montants vérifiés contre TAQ : 488,52 $ (1500 Limited) et 4 946,52 $ (1500 RHO).
- Financement (`hooks/useCalculator.ts`) : même taxe ajoutée au montant avant TPS/TVQ, pour chaque option
  (`luxuryTaxOption1` / `luxuryTaxOption2`), le modèle de l'inventaire choisi étant transmis (`vehicleModel`).
- Affichage : ligne « Taxe de luxe fédérale » dans les cartes de location et de financement, l'aperçu de location
  et la feuille de financement imprimée, seulement quand elle est plus grande que 0.
- Tests : `frontend/tests/luxuryTax.test.ts` (6).

**Code de modèle déduit.** Une fiche d'inventaire sans code (Gladiator Sport 4x4 #46058) laissait le choix entre
« Gladiator (JTJL98) » et « Gladiator (excluding all JTJL98 models) » : le calcul prenait le taux alternatif
que TAQ n'offre pas pour la Sport.
- `services/model_code_suggest.infer_code` : code déduit de la version seulement si le référentiel de l'année
  n'en connaît qu'un (« Sport 4x4 » → JTJL98). Plusieurs codes possibles (Ram 1500 Big Horn...) : rien n'est deviné.
- `routers/inventory._attach_program_matches` : quand le programme reste douteux faute de code, on réessaie avec
  le code déduit ; s'il tranche, `program_match.inferred_code` le note. La fiche elle-même n'est pas modifiée.
- Tests : `backend/tests/test_code_deduit_version.py` (4).
