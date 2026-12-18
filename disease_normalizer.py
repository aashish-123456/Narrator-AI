import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import networkx as nx
import json
import time
from typing import Dict, List, Optional, Tuple
import re
from pathlib import Path
import difflib
import numpy as np

try:
    from sentence_transformers import SentenceTransformer
except Exception:
    SentenceTransformer = None

# Configure page
st.set_page_config(
    page_title="Global Disease Intelligence Platform",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Professional Custom CSS with distinctive aesthetic
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;700;900&family=Space+Mono:wght@400;700&family=Work+Sans:wght@300;400;500;600&display=swap');
    
    /* Global Theme */
    :root {
        --primary-dark: #0A0E27;
        --primary-blue: #1E40AF;
        --accent-cyan: #06B6D4;
        --accent-amber: #F59E0B;
        --text-primary: #F8FAFC;
        --text-secondary: #CBD5E1;
        --card-bg: rgba(30, 41, 59, 0.6);
        --border-glow: rgba(6, 182, 212, 0.3);
    }
    
    /* Reset Streamlit defaults */
    .stApp {
        background: linear-gradient(135deg, #0A0E27 0%, #1E293B 50%, #0F172A 100%);
        font-family: 'Work Sans', sans-serif;
    }
    
    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    
    /* Main container */
    .main .block-container {
        padding: 2rem 3rem;
        max-width: 1400px;
    }
    
    /* Hero Header */
    .hero-header {
        text-align: center;
        padding: 3rem 0 2rem 0;
        position: relative;
        margin-bottom: 3rem;
    }
    
    .hero-title {
        font-family: 'Playfair Display', serif;
        font-size: 4rem;
        font-weight: 900;
        background: linear-gradient(135deg, #06B6D4 0%, #3B82F6 50%, #8B5CF6 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        letter-spacing: -0.02em;
        margin-bottom: 1rem;
        text-shadow: 0 0 40px rgba(6, 182, 212, 0.3);
    }
    
    .hero-subtitle {
        font-family: 'Space Mono', monospace;
        font-size: 1.1rem;
        color: var(--text-secondary);
        letter-spacing: 0.15em;
        text-transform: uppercase;
        font-weight: 400;
    }
    
    .hero-description {
        font-size: 1.2rem;
        color: var(--text-secondary);
        max-width: 800px;
        margin: 1.5rem auto 0;
        line-height: 1.6;
    }
    
    /* Input Section */
    .input-container {
        background: var(--card-bg);
        backdrop-filter: blur(20px);
        border: 1px solid var(--border-glow);
        border-radius: 20px;
        padding: 2.5rem;
        margin-bottom: 2rem;
        box-shadow: 0 20px 60px rgba(0, 0, 0, 0.4), 
                    0 0 40px rgba(6, 182, 212, 0.1);
    }
    
    .input-label {
        font-family: 'Space Mono', monospace;
        font-size: 0.9rem;
        color: var(--accent-cyan);
        letter-spacing: 0.1em;
        text-transform: uppercase;
        margin-bottom: 1rem;
        display: block;
    }
    
    /* Streamlit input styling */
    .stTextInput > div > div > input {
        background: rgba(15, 23, 42, 0.8) !important;
        border: 2px solid rgba(6, 182, 212, 0.3) !important;
        border-radius: 12px !important;
        color: var(--text-primary) !important;
        font-size: 1.1rem !important;
        padding: 1.2rem 1.5rem !important;
        font-family: 'Work Sans', sans-serif !important;
        transition: all 0.3s ease !important;
    }
    
    .stTextInput > div > div > input:focus {
        border-color: var(--accent-cyan) !important;
        box-shadow: 0 0 0 3px rgba(6, 182, 212, 0.1), 
                    0 0 30px rgba(6, 182, 212, 0.2) !important;
    }
    
    .stTextInput > div > div > input::placeholder {
        color: rgba(203, 213, 225, 0.4) !important;
    }
    
    /* Button styling */
    .stButton > button {
        background: linear-gradient(135deg, #06B6D4 0%, #0EA5E9 100%) !important;
        color: white !important;
        border: none !important;
        border-radius: 12px !important;
        padding: 1rem 3rem !important;
        font-size: 1.1rem !important;
        font-weight: 600 !important;
        font-family: 'Space Mono', monospace !important;
        letter-spacing: 0.05em !important;
        text-transform: uppercase !important;
        cursor: pointer !important;
        transition: all 0.3s ease !important;
        box-shadow: 0 10px 30px rgba(6, 182, 212, 0.3) !important;
        width: 100% !important;
    }
    
    .stButton > button:hover {
        transform: translateY(-2px) !important;
        box-shadow: 0 15px 40px rgba(6, 182, 212, 0.4) !important;
        background: linear-gradient(135deg, #0EA5E9 0%, #06B6D4 100%) !important;
    }
    
    /* Results Card */
    .results-card {
        background: var(--card-bg);
        backdrop-filter: blur(20px);
        border: 1px solid var(--border-glow);
        border-radius: 20px;
        padding: 2rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 20px 60px rgba(0, 0, 0, 0.4);
        animation: slideUp 0.5s ease;
    }
    
    @keyframes slideUp {
        from {
            opacity: 0;
            transform: translateY(30px);
        }
        to {
            opacity: 1;
            transform: translateY(0);
        }
    }
    
    .card-header {
        font-family: 'Playfair Display', serif;
        font-size: 2rem;
        font-weight: 700;
        color: var(--text-primary);
        margin-bottom: 1.5rem;
        padding-bottom: 1rem;
        border-bottom: 2px solid rgba(6, 182, 212, 0.2);
    }
    
    .canonical-disease {
        font-family: 'Playfair Display', serif;
        font-size: 2.5rem;
        font-weight: 900;
        background: linear-gradient(135deg, #06B6D4 0%, #8B5CF6 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        margin-bottom: 2rem;
        text-align: center;
    }
    
    /* Section Headers */
    .section-header {
        font-family: 'Space Mono', monospace;
        font-size: 0.85rem;
        color: var(--accent-amber);
        letter-spacing: 0.15em;
        text-transform: uppercase;
        margin: 2rem 0 1rem 0;
        padding-left: 1rem;
        border-left: 4px solid var(--accent-amber);
    }
    
    /* Term Lists */
    .term-list {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
        gap: 0.8rem;
        margin-bottom: 1.5rem;
    }
    
    .term-item {
        background: rgba(15, 23, 42, 0.6);
        border: 1px solid rgba(6, 182, 212, 0.2);
        border-radius: 10px;
        padding: 0.8rem 1.2rem;
        color: var(--text-primary);
        font-size: 0.95rem;
        transition: all 0.3s ease;
        cursor: default;
    }
    
    .term-item:hover {
        background: rgba(6, 182, 212, 0.1);
        border-color: var(--accent-cyan);
        transform: translateX(5px);
    }
    
    /* Language sections */
    .language-section {
        background: rgba(15, 23, 42, 0.4);
        border-radius: 12px;
        padding: 1.5rem;
        margin-bottom: 1rem;
        border-left: 4px solid var(--accent-cyan);
    }
    
    .language-name {
        font-family: 'Space Mono', monospace;
        font-size: 1rem;
        color: var(--accent-cyan);
        font-weight: 700;
        margin-bottom: 0.8rem;
        letter-spacing: 0.05em;
    }
    
    .language-terms {
        display: flex;
        flex-wrap: wrap;
        gap: 0.6rem;
    }
    
    .language-term {
        background: rgba(6, 182, 212, 0.15);
        border: 1px solid rgba(6, 182, 212, 0.3);
        border-radius: 8px;
        padding: 0.5rem 1rem;
        color: var(--text-primary);
        font-size: 0.9rem;
    }
    
    /* Metrics */
    .metric-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 1.5rem;
        margin: 2rem 0;
    }
    
    .metric-card {
        background: rgba(15, 23, 42, 0.6);
        border: 1px solid rgba(6, 182, 212, 0.3);
        border-radius: 15px;
        padding: 1.5rem;
        text-align: center;
        transition: all 0.3s ease;
    }
    
    .metric-card:hover {
        transform: translateY(-5px);
        box-shadow: 0 10px 30px rgba(6, 182, 212, 0.2);
    }
    
    .metric-value {
        font-family: 'Playfair Display', serif;
        font-size: 2.5rem;
        font-weight: 900;
        color: var(--accent-cyan);
        margin-bottom: 0.5rem;
    }
    
    .metric-label {
        font-family: 'Space Mono', monospace;
        font-size: 0.75rem;
        color: var(--text-secondary);
        text-transform: uppercase;
        letter-spacing: 0.1em;
    }
    
    /* Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 1rem;
        background: transparent;
        border-bottom: 2px solid rgba(6, 182, 212, 0.2);
    }
    
    .stTabs [data-baseweb="tab"] {
        font-family: 'Space Mono', monospace;
        font-size: 0.9rem;
        color: var(--text-secondary);
        background: transparent;
        border: none;
        padding: 1rem 1.5rem;
        font-weight: 600;
        letter-spacing: 0.05em;
    }
    
    .stTabs [aria-selected="true"] {
        color: var(--accent-cyan);
        border-bottom: 3px solid var(--accent-cyan);
    }
    
    /* Loading Animation */
    .loading-container {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        padding: 4rem;
    }
    
    .loading-spinner {
        width: 60px;
        height: 60px;
        border: 4px solid rgba(6, 182, 212, 0.1);
        border-top: 4px solid var(--accent-cyan);
        border-radius: 50%;
        animation: spin 1s linear infinite;
    }
    
    @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
    
    .loading-text {
        margin-top: 1.5rem;
        font-family: 'Space Mono', monospace;
        color: var(--text-secondary);
        font-size: 0.9rem;
        letter-spacing: 0.1em;
    }
    
    /* Success/Error Messages */
    .stSuccess, .stError, .stWarning {
        background: var(--card-bg) !important;
        border-radius: 12px !important;
        border-left: 4px solid var(--accent-cyan) !important;
        font-family: 'Work Sans', sans-serif !important;
    }
    
    /* Download Button */
    .download-section {
        display: flex;
        gap: 1rem;
        margin-top: 2rem;
    }
    
    /* Expander */
    .streamlit-expanderHeader {
        background: rgba(15, 23, 42, 0.4) !important;
        border-radius: 10px !important;
        font-family: 'Space Mono', monospace !important;
        color: var(--text-primary) !important;
    }
    
    /* Code blocks */
    code {
        background: rgba(15, 23, 42, 0.8) !important;
        color: var(--accent-cyan) !important;
        padding: 0.3rem 0.6rem !important;
        border-radius: 6px !important;
        font-family: 'Space Mono', monospace !important;
    }
</style>
""", unsafe_allow_html=True)


class DynamicDiseaseIntelligence:
    """Dynamic disease intelligence from local/global dictionary files (offline)."""
    
    def __init__(self):
        self.database = self._load_dictionaries()
        self._semantic_ready = False
        self._semantic_model = None
        self._term_embeddings = None
        self._term_records = []
        self._build_semantic_index()
    
    def fetch_disease_intelligence(self, disease_name: str) -> Optional[Dict]:
        q = self._norm(disease_name)
        if not q:
            return None

        best = None
        best_score = 0.0
        for rec in self.database.values():
            hay = [rec.get("canonical_name", "")] + rec.get("clinical_terms", []) + rec.get("patient_expressions", [])
            hay += [t for terms in rec.get("multilingual_names", {}).values() for t in terms]
            terms = [self._norm(str(t)) for t in hay if t]
            score = self._score_match(q, terms)
            if score > best_score:
                best_score = score
                best = rec

        # Semantic fallback (NLP sentence embeddings)
        if (best_score < 0.78) and self._semantic_ready:
            sem_rec, sem_score = self._semantic_match(disease_name)
            if sem_rec is not None and sem_score > best_score:
                best = sem_rec
                best_score = sem_score
        if best:
            out = dict(best)
            if best_score >= 0.92:
                out["confidence"] = "high"
            elif best_score >= 0.78:
                out["confidence"] = "medium"
            else:
                out["confidence"] = "low"
            return out
        return {"canonical_name": disease_name.title(), "confidence": "low", "clinical_terms": [], "research_terminology": [], "physician_language": [], "patient_expressions": [], "multilingual_names": {}, "medical_codes": {"icd10": "N/A", "icd10_alternatives": [], "snomed_ct": "N/A", "mesh_terms": []}, "detection_criteria": [], "synonyms_by_context": {}}

    def _build_semantic_index(self) -> None:
        if SentenceTransformer is None or not self.database:
            return
        try:
            self._semantic_model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
            terms = []
            records = []
            for rec in self.database.values():
                hay = [rec.get("canonical_name", "")] + rec.get("clinical_terms", []) + rec.get("patient_expressions", [])
                hay += [t for tlist in rec.get("multilingual_names", {}).values() for t in tlist]
                seen = set()
                for t in hay:
                    if not t:
                        continue
                    tx = str(t).strip()
                    k = tx.lower()
                    if not tx or k in seen:
                        continue
                    seen.add(k)
                    terms.append(tx)
                    records.append(rec)
            if not terms:
                return
            emb = self._semantic_model.encode(terms, normalize_embeddings=True, show_progress_bar=False)
            self._term_embeddings = np.array(emb, dtype=np.float32)
            self._term_records = records
            self._semantic_ready = True
        except Exception:
            self._semantic_ready = False

    def _semantic_match(self, query: str) -> Tuple[Optional[Dict], float]:
        try:
            q = self._semantic_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
            qv = np.array(q[0], dtype=np.float32)
            sims = self._term_embeddings @ qv
            idx = int(np.argmax(sims))
            score = float(sims[idx])
            # map cosine similarity to confidence-like score band
            scaled = max(0.0, min(1.0, (score + 1.0) / 2.0))
            return self._term_records[idx], scaled
        except Exception:
            return None, 0.0

    def _norm(self, s: str) -> str:
        s = s.lower().strip()
        s = re.sub(r"[^a-z0-9\s\-_/]", " ", s)
        s = re.sub(r"\s+", " ", s)
        return s

    def _score_match(self, q: str, terms: List[str]) -> float:
        if not q or not terms:
            return 0.0
        max_score = 0.0
        q_tokens = set(q.split())
        for t in terms:
            if not t:
                continue
            if q == t:
                return 1.0
            if q in t or t in q:
                max_score = max(max_score, 0.94)
            ratio = difflib.SequenceMatcher(None, q, t).ratio()
            max_score = max(max_score, ratio)
            t_tokens = set(t.split())
            if q_tokens and t_tokens:
                overlap = len(q_tokens & t_tokens) / max(1, len(q_tokens))
                max_score = max(max_score, overlap * 0.9)
        return max_score

    def _load_dictionaries(self) -> Dict:
        merged: Dict = {}
        for filename in ["global_disease_dictionary.json", "disease_dictionary.json", "diseases.json"]:
            p = Path(filename)
            if not p.exists():
                continue
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                payload = raw.get("diseases", raw.get("data", raw)) if isinstance(raw, dict) else raw
                items = payload.items() if isinstance(payload, dict) else enumerate(payload if isinstance(payload, list) else [])
                for key, rec in items:
                    if isinstance(rec, dict):
                        merged[str(key)] = self._normalize_record(str(key), rec)
            except Exception:
                continue
        return merged

    def _normalize_record(self, key: str, rec: Dict) -> Dict:
        def as_list(v):
            if v is None:
                return []
            if isinstance(v, list):
                return [str(x) for x in v if str(x).strip()]
            return [str(v)] if str(v).strip() else []
        return {
            "canonical_name": rec.get("canonical_name") or rec.get("name") or key.replace("_", " ").title(),
            "clinical_terms": as_list(rec.get("clinical_terms")) + as_list(rec.get("synonyms")),
            "research_terminology": as_list(rec.get("research_terminology")),
            "physician_language": as_list(rec.get("physician_language")),
            "patient_expressions": as_list(rec.get("patient_expressions")) + as_list(rec.get("lay_terms")),
            "multilingual_names": rec.get("multilingual_names") or rec.get("multilingual_terms") or rec.get("multilingual") or {},
            "medical_codes": {
                "icd10": rec.get("icd10", "N/A"),
                "icd10_alternatives": as_list(rec.get("icd10_alternatives")),
                "snomed_ct": rec.get("snomed_ct", "N/A"),
                "mesh_terms": as_list(rec.get("mesh_terms")),
            },
            "detection_criteria": rec.get("detection_criteria", []),
            "synonyms_by_context": rec.get("synonyms_by_context", {}),
        }


def create_network_visualization(disease_data: Dict) -> go.Figure:
    """Create interactive network graph"""
    G = nx.Graph()
    
    canonical = disease_data.get("canonical_name", "Unknown")
    
    # Central node
    G.add_node(canonical, node_type='canonical', size=60, group='canonical')
    
    # Add clinical terms
    for term in disease_data.get("clinical_terms", [])[:10]:
        G.add_node(term, node_type='clinical', size=35, group='clinical')
        G.add_edge(canonical, term)
    
    # Add physician language
    for term in disease_data.get("physician_language", [])[:8]:
        G.add_node(term, node_type='physician', size=30, group='physician')
        G.add_edge(canonical, term)
    
    # Add research terms
    for term in disease_data.get("research_terminology", [])[:8]:
        G.add_node(term, node_type='research', size=30, group='research')
        G.add_edge(canonical, term)
    
    # Add patient expressions
    for expr in disease_data.get("patient_expressions", [])[:10]:
        G.add_node(expr, node_type='patient', size=28, group='patient')
        G.add_edge(canonical, expr)
    
    # Add multilingual (sample from each language)
    multilingual = disease_data.get("multilingual_names", {})
    for lang, terms in list(multilingual.items())[:12]:
        if terms:
            node_label = f"{terms[0]} ({lang})"
            G.add_node(node_label, node_type='multilingual', size=30, group='multilingual')
            G.add_edge(canonical, node_label)
    
    # Layout
    pos = nx.spring_layout(G, k=2.5, iterations=50, seed=42)
    
    # Create edges
    edge_x, edge_y = [], []
    for edge in G.edges():
        x0, y0 = pos[edge[0]]
        x1, y1 = pos[edge[1]]
        edge_x.extend([x0, x1, None])
        edge_y.extend([y0, y1, None])
    
    edge_trace = go.Scatter(
        x=edge_x, y=edge_y,
        line=dict(width=0.8, color='rgba(6, 182, 212, 0.2)'),
        hoverinfo='none',
        mode='lines',
        showlegend=False
    )
    
    # Create node traces by type
    node_config = {
        'canonical': {'color': '#8B5CF6', 'name': 'Canonical Name'},
        'clinical': {'color': '#06B6D4', 'name': 'Clinical Terms'},
        'physician': {'color': '#3B82F6', 'name': 'Physician Language'},
        'research': {'color': '#10B981', 'name': 'Research Terms'},
        'patient': {'color': '#F59E0B', 'name': 'Patient Expressions'},
        'multilingual': {'color': '#EC4899', 'name': 'Multilingual'}
    }
    
    node_traces = []
    for node_type, config in node_config.items():
        node_x, node_y, node_text, node_sizes = [], [], [], []
        
        for node in G.nodes():
            if G.nodes[node].get('node_type') == node_type:
                x, y = pos[node]
                node_x.append(x)
                node_y.append(y)
                node_text.append(node)
                node_sizes.append(G.nodes[node]['size'])
        
        if node_x:
            trace = go.Scatter(
                x=node_x, y=node_y,
                mode='markers+text',
                name=config['name'],
                text=node_text,
                textposition="top center",
                textfont=dict(size=9, color='#F8FAFC'),
                marker=dict(
                    size=node_sizes,
                    color=config['color'],
                    line=dict(width=2, color='rgba(15, 23, 42, 0.8)')
                ),
                hovertext=node_text,
                hoverinfo='text'
            )
            node_traces.append(trace)
    
    fig = go.Figure(data=[edge_trace] + node_traces)
    
    fig.update_layout(
        title=dict(
            text=f"Global Disease Concept Map",
            font=dict(size=24, color='#F8FAFC', family='Playfair Display'),
            x=0.5,
            xanchor='center'
        ),
        showlegend=True,
        hovermode='closest',
        margin=dict(b=20, l=5, r=5, t=60),
        paper_bgcolor='rgba(15, 23, 42, 0.4)',
        plot_bgcolor='rgba(15, 23, 42, 0.4)',
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=700,
        legend=dict(
            font=dict(color='#F8FAFC', size=11, family='Space Mono'),
            bgcolor='rgba(15, 23, 42, 0.8)',
            bordercolor='rgba(6, 182, 212, 0.3)',
            borderwidth=1
        )
    )
    
    return fig


def create_export_dataframe(disease_data: Dict) -> pd.DataFrame:
    """Create comprehensive export dataframe"""
    rows = []
    
    canonical = disease_data.get("canonical_name", "Unknown")
    codes = disease_data.get("medical_codes", {})
    
    # Canonical
    rows.append({
        'Category': 'Canonical',
        'Context': 'Official',
        'Term': canonical,
        'Language': 'English',
        'ICD-10': codes.get('icd10', ''),
        'SNOMED CT': codes.get('snomed_ct', '')
    })
    
    # Clinical terms
    for term in disease_data.get("clinical_terms", []):
        rows.append({
            'Category': 'Clinical',
            'Context': 'Medical/Scientific',
            'Term': term,
            'Language': 'English',
            'ICD-10': '',
            'SNOMED CT': ''
        })
    
    # Research terminology
    for term in disease_data.get("research_terminology", []):
        rows.append({
            'Category': 'Research',
            'Context': 'Academic/Literature',
            'Term': term,
            'Language': 'English',
            'ICD-10': '',
            'SNOMED CT': ''
        })
    
    # Physician language
    for term in disease_data.get("physician_language", []):
        rows.append({
            'Category': 'Physician',
            'Context': 'Clinical Practice',
            'Term': term,
            'Language': 'English',
            'ICD-10': '',
            'SNOMED CT': ''
        })
    
    # Patient expressions
    for expr in disease_data.get("patient_expressions", []):
        rows.append({
            'Category': 'Patient',
            'Context': 'Lay/Colloquial',
            'Term': expr,
            'Language': 'English',
            'ICD-10': '',
            'SNOMED CT': ''
        })
    
    # Multilingual
    for language, terms in disease_data.get("multilingual_names", {}).items():
        for term in terms:
            rows.append({
                'Category': 'Multilingual',
                'Context': 'Translation',
                'Term': term,
                'Language': language,
                'ICD-10': '',
                'SNOMED CT': ''
            })
    
    return pd.DataFrame(rows)


def main():
    """Main application"""
    
    # Hero Header
    st.markdown("""
        <div class="hero-header">
            <div class="hero-title">DISEASE INTELLIGENCE</div>
            <div class="hero-subtitle">Global Medical Normalization Platform</div>
            <div class="hero-description">
                Instantly normalize any disease name into comprehensive clinical, research, and multilingual terminology
            </div>
        </div>
    """, unsafe_allow_html=True)
    
    # Input Section
    st.markdown('<div class="input-container">', unsafe_allow_html=True)
    st.markdown('<span class="input-label">🧬 Enter Disease or Medical Condition</span>', unsafe_allow_html=True)
    
    col1, col2 = st.columns([4, 1])
    with col1:
        disease_input = st.text_input(
            "",
            placeholder="Type any disease name, symptom, or medical term...",
            label_visibility="collapsed",
            key="disease_input"
        )
    with col2:
        search_button = st.button("ANALYZE", use_container_width=True)
    
    st.markdown('</div>', unsafe_allow_html=True)
    
    # Initialize intelligence system
    intelligence = DynamicDiseaseIntelligence()
    
    # Process query
    if search_button and disease_input:
        
        # Loading state
        with st.spinner(""):
            st.markdown("""
                <div class="loading-container">
                    <div class="loading-spinner"></div>
                    <div class="loading-text">ANALYZING GLOBAL MEDICAL DATABASES...</div>
                </div>
            """, unsafe_allow_html=True)
            
            # Fetch intelligence
            disease_data = intelligence.fetch_disease_intelligence(disease_input)
            
        if disease_data and disease_data.get("confidence") in {"high", "medium"}:
            
            canonical = disease_data.get("canonical_name", "Unknown")
            
            # Canonical Disease Display
            st.markdown(f'<div class="canonical-disease">{canonical}</div>', unsafe_allow_html=True)
            
            # Metrics
            st.markdown('<div class="metric-grid">', unsafe_allow_html=True)
            
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-value">{len(disease_data.get('clinical_terms', []))}</div>
                        <div class="metric-label">Clinical Terms</div>
                    </div>
                """, unsafe_allow_html=True)
            
            with col2:
                st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-value">{len(disease_data.get('patient_expressions', []))}</div>
                        <div class="metric-label">Patient Expressions</div>
                    </div>
                """, unsafe_allow_html=True)
            
            with col3:
                st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-value">{len(disease_data.get('multilingual_names', {}))}</div>
                        <div class="metric-label">Languages</div>
                    </div>
                """, unsafe_allow_html=True)
            
            with col4:
                codes = disease_data.get('medical_codes', {})
                st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-value">{codes.get('icd10', 'N/A')}</div>
                        <div class="metric-label">ICD-10 Code</div>
                    </div>
                """, unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)
            
            # Tabs
            tab1, tab2, tab3, tab4 = st.tabs([
                "📋 TERMINOLOGY", 
                "🌐 MULTILINGUAL", 
                "📊 VISUALIZATION",
                "💾 EXPORT"
            ])
            
            with tab1:
                st.markdown('<div class="results-card">', unsafe_allow_html=True)
                
                # Clinical Terms
                st.markdown('<div class="section-header">Clinical & Medical Terms</div>', unsafe_allow_html=True)
                st.markdown('<div class="term-list">', unsafe_allow_html=True)
                for term in disease_data.get("clinical_terms", []):
                    st.markdown(f'<div class="term-item">{term}</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)
                
                # Research Terminology
                st.markdown('<div class="section-header">Research & Academic Terminology</div>', unsafe_allow_html=True)
                st.markdown('<div class="term-list">', unsafe_allow_html=True)
                for term in disease_data.get("research_terminology", []):
                    st.markdown(f'<div class="term-item">{term}</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)
                
                # Physician Language
                st.markdown('<div class="section-header">Physician Clinical Practice</div>', unsafe_allow_html=True)
                st.markdown('<div class="term-list">', unsafe_allow_html=True)
                for term in disease_data.get("physician_language", []):
                    st.markdown(f'<div class="term-item">{term}</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)
                
                # Patient Expressions
                st.markdown('<div class="section-header">Patient Expressions & Lay Terms</div>', unsafe_allow_html=True)
                st.markdown('<div class="term-list">', unsafe_allow_html=True)
                for expr in disease_data.get("patient_expressions", []):
                    st.markdown(f'<div class="term-item">{expr}</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)
                
                # Context-based synonyms
                st.markdown('<div class="section-header">Context-Specific Terminology</div>', unsafe_allow_html=True)
                synonyms = disease_data.get("synonyms_by_context", {})
                for context, terms in synonyms.items():
                    with st.expander(f"📌 {context.replace('_', ' ').title()}"):
                        for term in terms:
                            st.markdown(f"• {term}")
                
                st.markdown('</div>', unsafe_allow_html=True)
            
            with tab2:
                st.markdown('<div class="results-card">', unsafe_allow_html=True)
                st.markdown('<div class="card-header">Global Translations</div>', unsafe_allow_html=True)
                
                multilingual = disease_data.get("multilingual_names", {})
                
                # Create columns for languages
                cols = st.columns(2)
                languages = list(multilingual.items())
                mid = len(languages) // 2
                
                with cols[0]:
                    for lang, terms in languages[:mid]:
                        st.markdown(f"""
                            <div class="language-section">
                                <div class="language-name">{lang}</div>
                                <div class="language-terms">
                                    {''.join([f'<div class="language-term">{term}</div>' for term in terms])}
                                </div>
                            </div>
                        """, unsafe_allow_html=True)
                
                with cols[1]:
                    for lang, terms in languages[mid:]:
                        st.markdown(f"""
                            <div class="language-section">
                                <div class="language-name">{lang}</div>
                                <div class="language-terms">
                                    {''.join([f'<div class="language-term">{term}</div>' for term in terms])}
                                </div>
                            </div>
                        """, unsafe_allow_html=True)
                
                st.markdown('</div>', unsafe_allow_html=True)
            
            with tab3:
                st.markdown('<div class="results-card">', unsafe_allow_html=True)
                
                fig = create_network_visualization(disease_data)
                st.plotly_chart(fig, use_container_width=True)
                
                st.markdown("""
                    <div style="text-align: center; color: #CBD5E1; font-size: 0.9rem; margin-top: 1rem; font-family: 'Space Mono', monospace;">
                        Interactive concept map showing relationships between terminology types
                    </div>
                """, unsafe_allow_html=True)
                
                st.markdown('</div>', unsafe_allow_html=True)
            
            with tab4:
                st.markdown('<div class="results-card">', unsafe_allow_html=True)
                st.markdown('<div class="card-header">Export Data</div>', unsafe_allow_html=True)
                
                df = create_export_dataframe(disease_data)
                
                st.dataframe(
                    df,
                    use_container_width=True,
                    height=400
                )
                
                col1, col2 = st.columns(2)
                
                with col1:
                    csv = df.to_csv(index=False)
                    st.download_button(
                        label="📄 DOWNLOAD CSV",
                        data=csv,
                        file_name=f"{canonical.lower().replace(' ', '_')}_intelligence.csv",
                        mime="text/csv",
                        use_container_width=True
                    )
                
                with col2:
                    json_str = json.dumps(disease_data, indent=2, ensure_ascii=False)
                    st.download_button(
                        label="📋 DOWNLOAD JSON",
                        data=json_str,
                        file_name=f"{canonical.lower().replace(' ', '_')}_intelligence.json",
                        mime="application/json",
                        use_container_width=True
                    )
                
                st.markdown('</div>', unsafe_allow_html=True)
        
        elif disease_data and disease_data.get("confidence") == "low":
            st.warning("⚠️ Could not confidently identify this as a medical condition. Please check the spelling or try a different term.")
        else:
            st.error("❌ Failed to fetch disease intelligence. Please try again.")
    
    elif search_button:
        st.warning("⚠️ Please enter a disease name or medical condition.")
    
    # Footer
    st.markdown("""
        <div style="text-align: center; padding: 3rem 0 2rem 0; color: #64748B;">
            <div style="font-family: 'Space Mono', monospace; font-size: 0.75rem; letter-spacing: 0.1em;">
                POWERED BY ANTHROPIC CLAUDE AI • REAL-TIME MEDICAL INTELLIGENCE
            </div>
        </div>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
