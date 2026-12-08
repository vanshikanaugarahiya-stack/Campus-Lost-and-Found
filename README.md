# Lost & Found System
### Web-Based Lost and Found System for Efficient Recovery and Management of Misplaced Items
*A College Minor Project*

---

## 📌 Project Overview
The **Campus Lost & Found System** is a web-based portal developed to solve the everyday problem of misplaced items across college campuses (such as lecture halls, computer labs, central libraries, cafeterias, hostels, and sports grounds).

Instead of relying on fragmented WhatsApp groups, notice boards, or misplaced sticky notes, this application provides a centralized, accessible platform where:
1. Students and faculty who lost belongings can file reports and search listings.
2. Finders and security staff can log found items along with handover locations and ownership verification questions.
3. **AI Smart Match Engine (Stage 3)** automatically compares lost item reports with active found items using Natural Language Processing (TF-IDF & Cosine Similarity) and highlights potential matches with explainable factors.
4. Campus Proctor / Admin office can monitor, track, resolve, and maintain official records of recovered property.

---

## 🛠️ Technology Stack
- **Backend**: Python Flask 3.x
- **Database**: SQLite3 (Embedded, lightweight, zero-configuration)
- **AI / NLP Matching Engine**: Pure Python TF-IDF Vectorization & Cosine Similarity (`ai_matching.py`)
- **Frontend**: HTML5, CSS3, JavaScript (Vanilla ES6), Bootstrap 5.3.3
- **Icons & Typography**: Bootstrap Icons, Google Fonts (Inter)
- **Computer Vision (Future Stage)**: OpenCV feature extraction and image similarity matching

---

## 📁 Project Directory Structure
```
LostAndFound/
│
├── app.py                  # Main Flask application file and route controllers
├── ai_matching.py          # Stage 3 AI Smart Match Engine (TF-IDF & Cosine Similarity)
├── requirements.txt        # Python package dependencies
├── README.md               # Complete project documentation and run guide
│
├── database/
│   ├── schema.sql          # SQLite table definitions and indexes
│   ├── db.py               # Database connection helper and initial seed data
│   └── lost_and_found.db   # Auto-generated SQLite database file
│
├── templates/              # Jinja2 HTML templates
│   ├── base.html           # Base layout with navbar, flash messages, and footer
│   ├── index.html          # 1. Home page (Hero, search, stats, workflow, recent feed)
│   ├── lost_items.html     # 2. Browse Lost Items directory with filters
│   ├── found_items.html    # 3. Browse Found Items directory with filters
│   ├── report_lost.html    # 4. Report Lost Item submission form
│   ├── report_found.html   # 5. Report Found Item submission form
│   ├── item_detail.html    # 6. Item Details page + AI Smart Matches section
│   ├── admin.html          # 7. Proctor / Admin Management Dashboard
│   ├── 404.html            # Error page: Not Found
│   └── 500.html            # Error page: Server Error
│
├── static/
│   ├── css/
│   │   └── style.css       # Custom modern responsive styling
│   ├── js/
│   │   └── main.js         # Client-side scripts (image preview, auto-dismiss alerts)
│   └── images/
│       └── placeholder.svg # Fallback SVG graphic for items without photo
│
└── uploads/                # Directory for user-uploaded item images
    └── .gitkeep
```

---

## 🚀 Setup & Execution Guide

### 1. Prerequisites
- Python 3.9 or higher installed on your computer.

### 2. Install Required Dependencies
Open your terminal in the project directory and run:
```bash
pip install -r requirements.txt
```

### 3. Initialize the SQLite Database
The SQLite database automatically initializes and populates realistic sample campus data on first run, or you can run:
```bash
python database/db.py
```

### 4. Start the Flask Application
Run the Flask server:
```bash
python app.py
```

### 5. Access the Web Application
Open your web browser and navigate to:
```
http://127.0.0.1:5000/
```

---

## 🧠 Stage 3: AI Smart Match Engine (`ai_matching.py`)

### 1. Overview
The **AI Smart Match Engine** is a lightweight, local NLP module designed to automatically compare lost item reports with active found items and rank potential matches based on similarity. It requires **no paid external APIs or API keys** and runs completely offline using standard Python mathematical foundations.

### 2. NLP Pipeline
1. **Text Preprocessing & Normalization**:
   - Converts input to lowercase and strips special characters while preserving model numbers (e.g., `fx-991ex`, `s21`).
   - Filters out standard English stopwords (`the`, `is`, `on`, `at`, `for`, etc.) using a curated domain dictionary.
2. **TF-IDF Vectorization**:
   - Computes **Term Frequency (TF)**: $\text{TF}(t, d) = \frac{\text{count}(t, d)}{\text{total terms in } d}$
   - Computes **Inverse Document Frequency (IDF)**: $\text{IDF}(t, D) = \ln\left(1 + \frac{|D|}{1 + \text{doc\_freq}(t)}\right) + 1.0$
   - Computes TF-IDF vector: $\vec{w}(t, d) = \text{TF}(t, d) \times \text{IDF}(t, D)$
3. **Cosine Similarity**:
   - Computes the angular similarity between multidimensional TF-IDF vectors:
     $$\text{CosineSimilarity}(\vec{u}, \vec{v}) = \frac{\sum_{t} u_t \cdot v_t}{\sqrt{\sum_t u_t^2} \cdot \sqrt{\sum_t v_t^2}}$$

### 3. Multi-Factor Weighted Scoring Formula
To reflect real-world campus recovery, the final match score ($0 - 100\%$) combines multiple weighted signals:
- **Title Text Similarity (35%)**: TF-IDF Cosine Similarity and token overlap between item titles.
- **Description Similarity (25%)**: TF-IDF Cosine Similarity on detailed item descriptions.
- **Category Compatibility (25%)**: Exact match gives full 25%, related categories receive partial credit, incompatible categories receive 0%.
- **Campus Location Proximity (15%)**: Evaluates shared campus landmark tokens (e.g., *Central Library*, *Block C Room 204*, *Cafeteria*).
- **Distinctive Feature Keyword Bonus (up to +10%)**: Rewarded for matching brand names, colors, and specific model numbers.
- **Incompatibility Penalty**: If categories are completely unrelated, the score is penalized and capped below the display threshold.

### 4. Explainable Match Factors
For transparency and college viva defense, each match result generates specific human-readable factors, such as:
- `✓ Same category (Stationery)`
- `✓ Highly similar item title & name`
- `✓ Matching campus area (Block C, Room 204)`
- `✓ Common keywords: casio, scientific, calculator`

### 5. Threshold & Safety
- **Threshold**: Only results with $\ge 50\%$ match score are displayed. If no found items cross 50%, the UI displays: *"No strong potential matches found yet."*
- **Privacy Protection**: Finder contact information (phone, email) is kept hidden in the match preview card to protect privacy. Claimants can click **"View Found Item"** to review details and answer the ownership verification question.

---

## 📦 Implemented Functionality Across Stages

### Stage 1: Foundation
- Flask routing, SQLite schema, Jinja templates, responsive Bootstrap 5 interface.
- 7 core pages: Home, Browse Lost, Browse Found, Report Lost, Report Found, Item Detail, and Admin Dashboard.

### Stage 2: Dynamic Reporting & Storage
- Dynamic form submissions for Lost and Found reports with client and server-side validation.
- Secure image uploads (`uploads/`) restricted to JPG, JPEG, PNG, WEBP with unique timestamp + UUID naming.
- Real-time homepage counters and dynamic sorting (`ORDER BY id DESC`).
- Admin resolution and deletion actions.

### Stage 3: AI Smart Match
- Pure Python TF-IDF and Cosine Similarity matching engine (`ai_matching.py`).
- Automatic match detection immediately upon submitting a lost item report.
- Dedicated "AI Smart Matches" section on the lost-item detail page with match percentage badges, progress bars, explainable factors, and direct links to found items.

---

## 🔮 Future Scope & Upcoming Stages
- **Stage 4**: OpenCV Computer Vision Image Similarity Engine (SIFT/ORB feature matching between photos) & Student Single-Sign-On (SSO) Authentication.
