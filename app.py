import streamlit as st
import yt_dlp
import sqlite3
import os
from faster_whisper import WhisperModel
from fpdf import FPDF
from datetime import datetime
import hashlib

# ------------------- ENV FIX -------------------
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"

# ------------------- CONFIG -------------------
st.set_page_config(page_title="YouTube → Smart Notes AI", page_icon="📝", layout="wide")
st.title("📝 YouTube to Smart Notes")
st.markdown("**Audio Extraction → Whisper STT → AI Summary & Key Points → PDF**")

# ------------------- DATABASE -------------------
def init_db():
    conn = sqlite3.connect("yt_notes.db")
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS notes 
                 (id INTEGER PRIMARY KEY, url TEXT, title TEXT, transcript TEXT, 
                  summary TEXT, key_points TEXT, timestamp TEXT)''')
    conn.commit()
    conn.close()

init_db()

def save_to_db(url, title, transcript, summary, key_points):
    conn = sqlite3.connect("yt_notes.db")
    c = conn.cursor()
    key_points_str = "\n".join(key_points)
    c.execute("INSERT INTO notes (url, title, transcript, summary, key_points, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
              (url, title, transcript, summary, key_points_str, datetime.now().strftime("%Y-%m-%d %H:%M")))
    conn.commit()
    conn.close()

# ------------------- AUDIO DOWNLOAD -------------------
def download_audio(youtube_url):
    output_dir = "downloads"
    os.makedirs(output_dir, exist_ok=True)

    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': f'{output_dir}/%(id)s.%(ext)s',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
        }],
        'quiet': True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(youtube_url, download=True)
            title = info.get('title', 'Unknown Title')

            video_id = info.get("id")
            audio_path = os.path.join(output_dir, f"{video_id}.mp3")

            return audio_path, title

    except Exception as e:
        st.error(f"Download error: {e}")
        return None, None

# ------------------- WHISPER -------------------
@st.cache_resource
def load_whisper_model():
    return WhisperModel(
        "base",
        device="cpu",
        compute_type="int8",
        download_root="models"
    )

def transcribe_audio(audio_path):
    model = load_whisper_model()
    segments, _ = model.transcribe(audio_path, beam_size=5, language="en")
    return " ".join([seg.text for seg in segments])

# ------------------- NLP (NO ERRORS VERSION) -------------------
def generate_notes(transcript):
    sentences = transcript.split('. ')

    # Filter meaningful sentences
    sentences = [s.strip() for s in sentences if len(s.strip()) > 40]

    if len(sentences) == 0:
        return "No summary available.", []

    summary = '. '.join(sentences[:5])
    key_points = sentences[:5]

    return summary, key_points

# ------------------- PDF FIX -------------------
def clean_text(text):
    return text.encode("latin-1", "ignore").decode("latin-1")

class PDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 15)
        self.cell(0, 10, 'YouTube Smart Notes', ln=True, align='C')
        self.ln(10)

    def chapter_title(self, title):
        self.set_font('Arial', 'B', 12)
        self.cell(0, 10, clean_text(title), ln=True)
        self.ln(5)

    def chapter_body(self, body):
        self.set_font('Arial', '', 11)
        self.multi_cell(0, 6, clean_text(body))
        self.ln()

def create_pdf(title, url, transcript, summary, key_points):
    pdf = PDF()
    pdf.add_page()

    pdf.chapter_title("Video Title:")
    pdf.chapter_body(title)

    pdf.chapter_title("YouTube URL:")
    pdf.chapter_body(url)

    pdf.chapter_title("AI Summary:")
    pdf.chapter_body(summary)

    pdf.chapter_title("Key Points:")
    for point in key_points:
        pdf.chapter_body(f"- {point}")

    pdf.chapter_title("Transcript (excerpt):")
    pdf.chapter_body(transcript[:3000])

    filename = f"notes_{hashlib.md5(url.encode()).hexdigest()[:8]}.pdf"
    pdf.output(filename)
    return filename

# ------------------- UI -------------------
url = st.text_input("Paste YouTube URL here:")

if st.button("🚀 Generate Smart Notes"):
    if url:
        with st.spinner("1/3 Extracting audio..."):
            audio_path, title = download_audio(url)

        if audio_path:
            with st.spinner("2/3 Transcribing..."):
                transcript = transcribe_audio(audio_path)

            with st.spinner("3/3 Generating notes..."):
                summary, key_points = generate_notes(transcript)

            save_to_db(url, title, transcript, summary, key_points)

            st.success("✅ Done!")

            col1, col2 = st.columns([2, 1])

            with col1:
                st.subheader("📜 Transcript")
                st.text_area("", transcript, height=300)

            with col2:
                st.subheader("📌 Key Points")
                for p in key_points:
                    st.write("•", p)

                st.subheader("📝 Summary")
                st.info(summary)

            pdf_file = create_pdf(title, url, transcript, summary, key_points)

            with open(pdf_file, "rb") as f:
                st.download_button("📥 Download PDF", f, file_name=pdf_file)

            os.remove(pdf_file)

        else:
            st.error("Audio download failed")
    else:
        st.warning("Enter URL")

# ------------------- HISTORY -------------------
st.divider()
st.subheader("📚 History")

conn = sqlite3.connect("yt_notes.db")
notes = conn.execute("SELECT title, timestamp FROM notes ORDER BY timestamp DESC").fetchall()
conn.close()

for n in notes:
    st.write(f"• {n[0]} — {n[1]}")