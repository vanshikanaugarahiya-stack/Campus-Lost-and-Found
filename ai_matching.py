"""
AI Smart Match Engine for Campus Lost & Found System
Stage 3: NLP-Based Lost-Found Matching Module

Techniques:
1. Text Preprocessing & Normalization (Lowercasing, Regex Tokenization, Stopwords Filtering)
2. TF-IDF (Term Frequency - Inverse Document Frequency) Vectorization
3. Cosine Similarity Computation for Vector Proximity
4. Multi-Factor Weighted Scoring:
   - Item Category Compatibility (25%)
   - Item Title Text Similarity (35%)
   - Item Description Similarity (25%)
   - Campus Location Proximity (15%)
   - Distinctive Feature Keyword Boosts
5. Dynamic Explainable Match Factors Generation (for viva and user clarity)
"""

import math
import re
from collections import Counter


# Curated list of common English stopwords to filter non-informative terms
STOPWORDS = {
    'a', 'about', 'above', 'after', 'again', 'against', 'all', 'am', 'an', 'and',
    'any', 'are', 'aren\'t', 'as', 'at', 'be', 'because', 'been', 'before', 'being',
    'below', 'between', 'both', 'but', 'by', 'can', 'cannot', 'could', 'did', 'do',
    'does', 'doing', 'down', 'during', 'each', 'few', 'for', 'from', 'further', 'had',
    'has', 'have', 'having', 'he', 'her', 'here', 'hers', 'herself', 'him', 'himself',
    'his', 'how', 'i', 'if', 'in', 'into', 'is', 'it', 'its', 'itself', 'just',
    'me', 'more', 'most', 'my', 'myself', 'no', 'nor', 'not', 'of', 'off', 'on',
    'once', 'only', 'or', 'other', 'our', 'ours', 'ourselves', 'out', 'over', 'own',
    'same', 'she', 'should', 'so', 'some', 'such', 'than', 'that', 'the', 'their',
    'theirs', 'them', 'themselves', 'then', 'there', 'these', 'they', 'this', 'those',
    'through', 'to', 'too', 'under', 'until', 'up', 'very', 'was', 'we', 'were',
    'what', 'when', 'where', 'which', 'while', 'who', 'whom', 'why', 'with', 'would',
    'you', 'your', 'yours', 'yourself', 'yourselves', 'item', 'found', 'lost', 'please'
}

# Generic / low-value terms that are too broad on their own to prove a match.
# Unlike STOPWORDS, these are retained with reduced weight (GENERIC_TERM_WEIGHT)
# so vague titles like "Book" still tokenize safely without causing false-positive matches.
GENERIC_LOW_VALUE_TERMS = {
    'book', 'books', 'textbook', 'notebook', 'notes',
    'item', 'items', 'thing', 'things', 'object', 'objects',
    'stuff', 'material', 'belonging', 'belongings', 'property',
    'missing', 'misplaced', 'lost', 'found', 'kept', 'left', 'picked',
    'card', 'bag', 'box', 'case', 'cover', 'color', 'colour'
}
GENERIC_TERM_WEIGHT = 0.2

# Key campus landmarks for location extraction & proximity scoring
CAMPUS_LANDMARKS = {
    'library', 'reading', 'cafeteria', 'canteen', 'audi', 'auditorium', 'oat',
    'theatre', 'hostel', 'lab', 'laboratory', 'block', 'gate', 'ground',
    'court', 'sports', 'gym', 'parking', 'reception', 'desk', 'counter',
    'classroom', 'hall', 'room', 'complex'
}

# Related/compatible category pairs for partial matching
COMPATIBLE_CATEGORIES = {
    ('Stationery', 'Books & Notes'),
    ('Books & Notes', 'Stationery'),
    ('Bags & Wallets', 'Personal Belongings'),
    ('Personal Belongings', 'Bags & Wallets'),
    ('Clothing & Accessories', 'Personal Belongings'),
    ('Personal Belongings', 'Clothing & Accessories'),
}


def normalize_and_tokenize(text):
    """
    Normalize raw text string into cleaned word tokens.
    1. Handles None / empty strings safely.
    2. Converts to lowercase.
    3. Uses regex to extract alphanumeric tokens (retaining hyphenated words like fx-991ex).
    4. Filters out standard stopwords and single-character noise.
    """
    if not text:
        return []

    # Lowercase and replace special symbols with spaces, preserving letters and digits
    cleaned = re.sub(r'[^a-zA-Z0-9\-\s]', ' ', str(text).lower())

    # Extract words of length >= 2
    tokens = re.findall(r'[a-zA-Z0-9]+(?:\-[a-zA-Z0-9]+)?', cleaned)

    # Filter out stopwords and pure numbers that have length 1
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


def compute_tf(tokens):
    """
    Compute Term Frequency (TF) for a tokenized document.
    TF(t, d) = count(t, d) / total_tokens_in_d
    """
    if not tokens:
        return {}

    counts = Counter(tokens)
    total = len(tokens)
    return {term: count / total for term, count in counts.items()}


def compute_idf(corpus_token_lists):
    """
    Compute Inverse Document Frequency (IDF) across a collection of documents.
    IDF(t, D) = ln(1 + (|D| / (1 + doc_freq(t)))) + 1.0 (smooth IDF formula)
    """
    num_docs = len(corpus_token_lists)
    if num_docs == 0:
        return {}

    # Count in how many documents each unique term appears
    doc_freq = Counter()
    for doc_tokens in corpus_token_lists:
        unique_terms = set(doc_tokens)
        for term in unique_terms:
            doc_freq[term] += 1

    idf = {}
    for term, freq in doc_freq.items():
        idf[term] = math.log(1.0 + (num_docs / (1.0 + freq))) + 1.0

    return idf


def get_term_weight(term):
    """
    Return term specificity weight.
    Generic terms (e.g. 'book', 'item', 'thing') receive low weight;
    specific item names, brands, colors, and model numbers receive full weight (1.0).
    """
    return GENERIC_TERM_WEIGHT if term in GENERIC_LOW_VALUE_TERMS else 1.0


def compute_tfidf_vector(tokens, idf_dict):
    """
    Compute TF-IDF weight vector for a given document.
    Weight(t, d) = TF(t, d) * IDF(t) * SpecificityWeight(t)
    """
    tf = compute_tf(tokens)
    vector = {}
    for term, tf_val in tf.items():
        idf_val = idf_dict.get(term, 1.0)
        vector[term] = tf_val * idf_val * get_term_weight(term)
    return vector


def cosine_similarity(vec1, vec2):
    """
    Calculate the cosine similarity between two TF-IDF weight vectors.
    Cosine Similarity = (vec1 . vec2) / (||vec1|| * ||vec2||)
    Returns a float in [0.0, 1.0].
    """
    if not vec1 or not vec2:
        return 0.0

    # Dot product of overlapping terms
    dot_product = sum(vec1[term] * vec2[term] for term in vec1 if term in vec2)
    if dot_product == 0.0:
        return 0.0

    # Euclidean norms
    norm1 = math.sqrt(sum(val ** 2 for val in vec1.values()))
    norm2 = math.sqrt(sum(val ** 2 for val in vec2.values()))

    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0

    return min(1.0, max(0.0, dot_product / (norm1 * norm2)))


def compute_token_jaccard(tokens1, tokens2):
    """
    Compute specificity-weighted Jaccard overlap between two token lists.
    Generic low-value words contribute minimal weight compared to specific keywords.
    """
    s1, s2 = set(tokens1), set(tokens2)
    if not s1 or not s2:
        return 0.0
    union = s1.union(s2)
    if not union:
        return 0.0
    inter_weight = sum(get_term_weight(t) for t in s1.intersection(s2))
    union_weight = sum(get_term_weight(t) for t in union)
    if union_weight == 0.0:
        return 0.0
    return inter_weight / union_weight


def compute_location_similarity(loc1, loc2):
    """
    Calculate geographic/campus landmark similarity between two locations.
    Evaluates shared landmark tokens (e.g., 'library', 'cafeteria', 'block c', 'room 204').
    """
    t1 = set(normalize_and_tokenize(loc1))
    t2 = set(normalize_and_tokenize(loc2))

    if not t1 or not t2:
        return 0.0, []

    common = t1.intersection(t2)
    if not common:
        return 0.0, []

    # Check for specific landmark matches (higher confidence)
    matched_landmarks = [t for t in common if t in CAMPUS_LANDMARKS or t.isdigit()]

    if matched_landmarks:
        # Strong location overlap
        score = min(1.0, 0.5 + (len(matched_landmarks) * 0.25))
        return score, list(common)

    # General word overlap
    jaccard = len(common) / len(t1.union(t2))
    return jaccard, list(common)


def compute_category_score(cat1, cat2):
    """
    Evaluate category compatibility.
    - Exact match: 1.0
    - Related/Compatible categories: 0.5
    - Incompatible: 0.0
    """
    if not cat1 or not cat2:
        return 0.0

    c1 = str(cat1).strip()
    c2 = str(cat2).strip()

    if c1.lower() == c2.lower():
        return 1.0

    if (c1, c2) in COMPATIBLE_CATEGORIES:
        return 0.5

    return 0.0


def extract_meaningful_keywords(tokens):
    """
    Extract distinct, specific descriptive keywords (length >= 3),
    excluding stopwords and generic low-value terms.
    """
    return [
        t for t in tokens
        if len(t) >= 3 and t not in STOPWORDS and t not in GENERIC_LOW_VALUE_TERMS
    ]


def calculate_match_score(lost_item, found_item, idf_dict):
    """
    Multi-Factor Weighted Smart Matching Engine.
    Computes a comprehensive similarity score (0 - 100%) and generates
    human-readable explainable match factors for college evaluation.

    Weights:
    - Specific Item Title Similarity: 38%
    - Meaningful Description Similarity: 30%
    - Category Compatibility: 17%
    - Campus Location Proximity: 15%
    - Specific Keyword Overlap Bonus: up to +10%

    Guards:
    - Generic words alone (e.g. 'book', 'item') are damped and cannot trigger a match.
    - Category and location alone (without specific textual evidence) cannot exceed 38%.
    """
    # 1. Tokenize each field safely
    lost_title_tokens = normalize_and_tokenize(lost_item.get('title', ''))
    found_title_tokens = normalize_and_tokenize(found_item.get('title', ''))

    lost_desc_tokens = normalize_and_tokenize(lost_item.get('description', ''))
    found_desc_tokens = normalize_and_tokenize(found_item.get('description', ''))

    # Combined full text for holistic TF-IDF comparison
    lost_all_tokens = lost_title_tokens + lost_desc_tokens
    found_all_tokens = found_title_tokens + found_desc_tokens

    # Identify specific (non-generic) tokens shared in titles and overall
    specific_title_overlap = {
        t for t in lost_title_tokens if t not in GENERIC_LOW_VALUE_TERMS
    }.intersection({
        t for t in found_title_tokens if t not in GENERIC_LOW_VALUE_TERMS
    })

    common_keywords = set(extract_meaningful_keywords(lost_all_tokens)).intersection(
        set(extract_meaningful_keywords(found_all_tokens))
    )

    # 2. Category Similarity (Weight: 17 points - cannot create a strong match alone)
    category_ratio = compute_category_score(lost_item.get('category'), found_item.get('category'))
    category_score = category_ratio * 17.0

    # 3. Title Similarity (Weight: 38 points)
    # Uses TF-IDF cosine similarity and specificity-weighted Jaccard
    v_title_lost = compute_tfidf_vector(lost_title_tokens, idf_dict)
    v_title_found = compute_tfidf_vector(found_title_tokens, idf_dict)
    title_cosine = cosine_similarity(v_title_lost, v_title_found)
    title_jaccard = compute_token_jaccard(lost_title_tokens, found_title_tokens)

    if specific_title_overlap:
        # Reward exact specific title word overlaps (brand, model, subject, color)
        title_ratio = max(title_cosine, title_jaccard * 0.95, (title_cosine + title_jaccard) / 2.0)
    else:
        # Only generic words (e.g. "book") overlapped in title; damp inflated 1-word cosine
        title_ratio = min(title_jaccard, title_cosine * GENERIC_TERM_WEIGHT)

    title_score = title_ratio * 38.0

    # 4. Description Similarity (Weight: 30 points)
    v_desc_lost = compute_tfidf_vector(lost_desc_tokens, idf_dict)
    v_desc_found = compute_tfidf_vector(found_desc_tokens, idf_dict)
    desc_cosine = cosine_similarity(v_desc_lost, v_desc_found)
    desc_jaccard = compute_token_jaccard(lost_desc_tokens, found_desc_tokens)

    specific_desc_overlap = {
        t for t in lost_desc_tokens if t not in GENERIC_LOW_VALUE_TERMS
    }.intersection({
        t for t in found_desc_tokens if t not in GENERIC_LOW_VALUE_TERMS
    })

    if specific_desc_overlap:
        desc_ratio = max(desc_cosine, (desc_cosine * 0.7 + desc_jaccard * 0.3))
    else:
        desc_ratio = min(desc_jaccard, desc_cosine * GENERIC_TERM_WEIGHT)

    desc_score = desc_ratio * 30.0

    # 5. Location Proximity (Weight: 15 points - cannot create a strong match alone)
    loc_ratio, common_loc_terms = compute_location_similarity(
        lost_item.get('location', ''),
        found_item.get('location', '')
    )
    location_score = loc_ratio * 15.0

    # 6. Overall Full-Text Cosine Similarity (Booster only when specific keywords overlap)
    v_all_lost = compute_tfidf_vector(lost_all_tokens, idf_dict)
    v_all_found = compute_tfidf_vector(found_all_tokens, idf_dict)
    full_cosine = cosine_similarity(v_all_lost, v_all_found)

    # 7. Distinctive Keyword Overlap Bonus (Brand, model, subject, color tokens)
    keyword_bonus = 0.0
    if len(common_keywords) >= 1:
        keyword_bonus += min(10.0, len(common_keywords) * 3.5)

    # Calculate initial composite score
    composite = category_score + title_score + desc_score + location_score + keyword_bonus

    # Full-text booster requires at least 2 specific shared keywords so generic terms don't inflate it
    if full_cosine > 0.6 and category_ratio > 0.0 and len(common_keywords) >= 2:
        composite = max(composite, (full_cosine * 80.0) + (category_ratio * 20.0))

    # Strict guard: do not allow a match based solely on generic words, category, or location
    if len(common_keywords) == 0:
        composite = min(composite, 38.0)

    # Strict penalty if categories are completely different and incompatible
    if category_ratio == 0.0:
        composite = min(composite * 0.5, 45.0)  # Incompatible categories capped under threshold

    # Clamp final score to integer percentage [0, 100]
    final_score = int(round(min(100.0, max(0.0, composite))))

    # 8. Dynamic Explainable Match Factors Generation
    factors = []

    # Category factor
    if category_ratio == 1.0:
        factors.append(f"Same category ({lost_item.get('category', 'Matching')})")
    elif category_ratio == 0.5:
        factors.append(f"Related category ({found_item.get('category')} ~ {lost_item.get('category')})")

    # Title & Text factor
    if title_ratio >= 0.4 and specific_title_overlap:
        factors.append("Highly similar item title & name")
    elif (desc_ratio >= 0.35 or full_cosine >= 0.35) and len(common_keywords) >= 1:
        factors.append("Similar description and distinguishing details")

    # Location factor
    if common_loc_terms:
        clean_terms = ", ".join(list(common_loc_terms)[:2])
        factors.append(f"Matching campus area ({clean_terms})")
    elif loc_ratio > 0.2:
        factors.append("Found in nearby campus location")

    # Shared keywords factor
    if common_keywords:
        sample_kw = ", ".join(sorted(common_keywords)[:3])
        factors.append(f"Common keywords: {sample_kw}")

    # Fallback factor if high score but specific factors not triggered
    if not factors and final_score >= 50:
        factors.append("Overall textual and contextual similarity")

    return final_score, factors


def find_matches_for_lost_item(lost_item, candidate_found_items, threshold=50, top_k=5):
    """
    Main entry point for AI matching.
    Compares one lost item against all active found items.
    Ranks results by similarity score descending, and filters by threshold.

    Returns:
        List of dictionaries with match metadata and explainable factors.
    """
    if not lost_item or not candidate_found_items:
        return []

    # Build corpus for IDF calculation:
    # Query lost item text + all candidate found items
    corpus = []
    # Add lost item tokens
    lost_tokens = (
        normalize_and_tokenize(lost_item.get('title', '')) +
        normalize_and_tokenize(lost_item.get('description', ''))
    )
    corpus.append(lost_tokens)

    # Add each found item tokens
    for fi in candidate_found_items:
        fi_tokens = (
            normalize_and_tokenize(fi.get('title', '')) +
            normalize_and_tokenize(fi.get('description', ''))
        )
        corpus.append(fi_tokens)

    # Compute IDF dictionary across the corpus
    idf_dict = compute_idf(corpus)

    matches = []
    lost_id = lost_item.get('id')

    for found_item in candidate_found_items:
        # Don't match an item against itself
        if found_item.get('id') == lost_id:
            continue

        score, factors = calculate_match_score(lost_item, found_item, idf_dict)

        # Only retain matches that meet or exceed the similarity threshold
        if score >= threshold:
            # Determine confidence label & UI color
            if score >= 80:
                match_label = "Strong Potential Match"
                badge_color = "success"
            elif score >= 65:
                match_label = "Potential Match"
                badge_color = "primary"
            else:
                match_label = "Possible Match"
                badge_color = "warning"

            matches.append({
                'found_item': found_item,
                'score': score,
                'match_label': match_label,
                'badge_color': badge_color,
                'factors': factors
            })

    # Rank by score descending (highest confidence first)
    matches.sort(key=lambda m: m['score'], reverse=True)

    return matches[:top_k]
