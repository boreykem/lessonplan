"""
AI Lesson Plan Studio - Python Backend Server (Flask)
Features:
- Dual file parsing (.docx using python-docx, .pdf using pypdf, .txt)
- AI Lesson Plan generation using Gemini Flash API or Smart Built-in Engine
- Official MoEYS Word (.docx) export generation
- Static file server for modern UI
"""

import os
import io
import json
import base64
import urllib.request
import urllib.error
import urllib.parse
import shutil
import threading
import random
import webbrowser
import hashlib
import asyncio
import re
from datetime import datetime
from flask import Flask, request, jsonify, send_file, send_from_directory, Response
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
import pypdf

app = Flask(__name__, static_folder=None)
import tempfile
try:
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
except Exception:
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), "alps_uploads")
    try:
        os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    except Exception:
        UPLOAD_FOLDER = tempfile.gettempdir()

# System Default Gemini API Key (configurable via GEMINI_API_KEY environment variable)
DEFAULT_SYSTEM_GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

# Preset Templates Data
PRESET_TEMPLATES = {
    "moeys_standard_5step": {
        "id": "moeys_standard_5step",
        "name": "កិច្ចតែងការស្តង់ដារ ៥ ជំហាន (ក្រសួងអប់រំ)",
        "badge": "ផ្លូវការ MoEYS",
        "description": "ទម្រង់កិច្ចតែងការទូទៅ ៥ ជំហាន សម្រាប់អនុវិទ្យាល័យ និងវិទ្យាល័យ"
    },
    "flipped_learning_5step": {
        "id": "flipped_learning_5step",
        "name": "កិច្ចតែងការតាមបែបត្រឡប់ (Flipped Learning)",
        "badge": "ថ្នាក់រៀនត្រឡប់ Flipped",
        "description": "ទម្រង់ថ្នាក់រៀនត្រឡប់ (Pre-Class Self-Study, In-Class Active Learning 70%, Exit Ticket) ជាមួយវិញ្ញាសាស្ទង់សមត្ថភាពមុនម៉ោង QCM 10 សំណួរ (កម្រិត 2-6-2)"
    },
    "backward_design_ubd": {
        "id": "backward_design_ubd",
        "name": "កិច្ចតែងការតាមបែបត្រឡប់ (Backward Design / UbD ៣ ដំណាក់កាល)",
        "badge": "បែបត្រឡប់ UbD",
        "description": "ទម្រង់តាមបែបត្រឡប់ ៣ ដំណាក់កាល (លទ្ធផលរំពឹងទុក, ភស្តុតាងវាយតម្លៃ, ផែនការបង្រៀន) និយមប្រើនៅ TEC / គរុកោសល្យ"
    },
    "moeys_primary": {
        "id": "moeys_primary",
        "name": "កិច្ចតែងការបឋមសិក្សា (ថ្នាក់ទី ១ ដល់ ទី ៦)",
        "badge": "បឋមសិក្សា",
        "description": "ទម្រង់ងាយស្រួល ផ្ដោតលើការចូលរួម និងល្បែងសិក្សាសម្រាប់កុមារតូច"
    },
    "moeys_stem_inquiry": {
        "id": "moeys_stem_inquiry",
        "name": "កិច្ចតែងការបែប STEM / 5E (វិទ្យាសាស្ត្រ និងពិសោធន៍)",
        "badge": "STEM & 5E",
        "description": "ទម្រង់ផ្អែកលើការស្រាវជ្រាវ (Engage, Explore, Explain, Elaborate, Evaluate)"
    }
}

# ==============================================================================
# Helper Functions for File Parsing
# ==============================================================================
def extract_text_from_file_bytes(filename, file_bytes):
    ext = os.path.splitext(filename)[1].lower()
    text = ""

    if ext in [".txt", ".text", ".json", ".md"]:
        text = file_bytes.decode("utf-8", errors="replace")

    elif ext == ".docx":
        doc_stream = io.BytesIO(file_bytes)
        doc = Document(doc_stream)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        
        # Also extract table text
        table_texts = []
        for table in doc.tables:
            for row in table.rows:
                row_str = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_str:
                    table_texts.append(row_str)
        
        text = "\n".join(paragraphs)
        if table_texts:
            text += "\n\n[តារាងក្នុងឯកសារ]\n" + "\n".join(table_texts)

    elif ext in [".pptx", ".ppt"]:
        # Method 1: python-pptx (standard, extracts shapes, paragraphs, tables, notes)
        try:
            from pptx import Presentation
            prs = Presentation(io.BytesIO(file_bytes))
            slides_text = []
            for idx, slide in enumerate(prs.slides, 1):
                slide_parts = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for p in shape.text_frame.paragraphs:
                            t = p.text.strip()
                            if t:
                                slide_parts.append(t)
                    if shape.has_table:
                        for row in shape.table.rows:
                            row_t = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                            if row_t:
                                slide_parts.append(row_t)
                # Check for speaker notes
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    note_t = slide.notes_slide.notes_text_frame.text.strip()
                    if note_t:
                        slide_parts.append(f"(កំណត់ចំណាំ: {note_t})")

                if slide_parts:
                    slides_text.append(f"[ស្លាយទី {idx}]\n" + "\n".join(slide_parts))

            res = "\n\n".join(slides_text).strip()
            if res:
                text = res
        except Exception:
            pass

        # Method 2: zipfile + regex fallback (100% immune to XML namespace / prefix errors)
        if not text:
            try:
                import zipfile
                import re
                slides_text = []
                with zipfile.ZipFile(io.BytesIO(file_bytes), 'r') as zf:
                    slide_names = [n for n in zf.namelist() if re.match(r'ppt/slides/slide\d+\.xml', n)]
                    slide_names.sort(key=lambda x: int(re.search(r'\d+', x).group()))
                    for idx, sname in enumerate(slide_names, 1):
                        xml_data = zf.read(sname).decode('utf-8', errors='ignore')
                        raw_texts = re.findall(r'<a:t[^>]*>(.*?)</a:t>', xml_data, re.DOTALL)
                        clean_texts = [
                            t.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').strip()
                            for t in raw_texts if t.strip()
                        ]
                        if clean_texts:
                            slides_text.append(f"[ស្លាយទី {idx}]\n" + "\n".join(clean_texts))
                text = "\n\n".join(slides_text).strip()
            except Exception as e:
                text = f"PowerPoint parsing notice: {e}"

    elif ext == ".pdf":
        pdf_stream = io.BytesIO(file_bytes)
        reader = pypdf.PdfReader(pdf_stream)
        pages_text = []
        for i, page in enumerate(reader.pages[:15]): # Read up to 15 pages
            p_txt = page.extract_text() or ""
            if p_txt.strip():
                pages_text.append(f"[ទំព័រ {i+1}]\n" + p_txt.strip())
        text = "\n\n".join(pages_text)

    else:
        # Only decode if printable text, otherwise ignore binary
        try:
            decoded = file_bytes.decode("utf-8")
            # If large proportion of nulls or unprintable, reject
            if decoded.count('\x00') == 0:
                text = decoded
            else:
                text = ""
        except Exception:
            text = ""

    return text.strip()


@app.route("/api/upload/lesson", methods=["POST"])
@app.route("/api/upload/template", methods=["POST"])
@app.route("/api/upload/parse", methods=["POST"])
def upload_and_parse_file():
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file uploaded"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"success": False, "error": "Empty filename"}), 400

    file_bytes = file.read()
    extracted_text = extract_text_from_file_bytes(file.filename, file_bytes)

    return jsonify({
        "success": True,
        "filename": file.filename,
        "text": extracted_text,
        "size": len(file_bytes)
    })


def get_khmer_date():
    khmer_nums = ["០", "១", "២", "៣", "៤", "៥", "៦", "៧", "៨", "៩"]
    months = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"]
    now = datetime.now()
    d_str = "".join(khmer_nums[int(d)] for d in str(now.day))
    y_str = "".join(khmer_nums[int(y)] for y in str(now.year))
    m_str = months[now.month - 1]
    return f"ថ្ងៃទី {d_str} ខែ {m_str} ឆ្នាំ {y_str}"


def is_flipped_learning_request(data):
    tmpl_type = (data.get("templateType") or "").lower()
    if tmpl_type == "flipped_learning":
        return True
    preset_id = (data.get("presetId") or "").lower()
    if preset_id == "flipped_learning_5step":
        return True
    method = (data.get("method") or "").lower()
    if "flipped" in method or "ថ្នាក់រៀនត្រឡប់" in method or "ការរៀនបែបត្រឡប់" in method or "តាមបែបត្រឡប់" in method:
        return True
    custom_template = (data.get("customTemplate") or "").lower()
    custom_name = (data.get("customTemplateFileName") or "").lower()
    if "flipped" in custom_template or "ថ្នាក់រៀនត្រឡប់" in custom_template or "ការរៀនបែបត្រឡប់" in custom_template or ("តាមបែបត្រឡប់" in custom_template and "backward" not in custom_template and "ubd" not in custom_template):
        return True
    if "flipped" in custom_name or "ថ្នាក់រៀនត្រឡប់" in custom_name or "តាមបែបត្រឡប់" in custom_name or "កិច្ចតែងការ_តាមបែបត្រឡប់" in custom_name:
        return True
    return False


def is_backward_design_request(data):
    if is_flipped_learning_request(data):
        return False
    preset_id = (data.get("presetId") or "").lower()
    if preset_id == "backward_design_ubd":
        return True
    custom_template = (data.get("customTemplate") or "").lower()
    custom_name = (data.get("customTemplateFileName") or "").lower()
    if "backward" in custom_template or "ubd" in custom_template or "ដំណាក់កាល" in custom_template:
        return True
    if "backward" in custom_name or "ubd" in custom_name:
        return True
    return False


def khmer_to_en_digits(text):
    if not text:
        return ""
    khmer_digits = "០១២៣៤៥៦៧៨៩"
    result = []
    for char in str(text):
        if char in khmer_digits:
            result.append(str(khmer_digits.index(char)))
        else:
            result.append(char)
    return "".join(result)


def to_khmer_number(num):
    khmer_digits = ["០", "១", "២", "៣", "៤", "៥", "៦", "៧", "៨", "៩"]
    return "".join(khmer_digits[int(d)] if d.isdigit() else d for d in str(num))


def parse_duration_to_minutes(duration_str):
    if not duration_str:
        return 60
    clean = khmer_to_en_digits(duration_str).lower()
    combo = re.search(r'(\d+(?:\.\d+)?)\s*(?:ម៉ោង|hour|h|hr)[\s\S]*?(\d+)\s*(?:នាទី|mn|min|m)', clean)
    if combo:
        return int(round(float(combo.group(1)) * 60)) + int(combo.group(2))
    hour = re.search(r'(\d+(?:\.\d+)?)\s*(?:ម៉ោង|hour|h|hr)', clean)
    if hour:
        return int(round(float(hour.group(1)) * 60))
    minute = re.search(r'(\d+)\s*(?:នាទី|mn|min|m)', clean)
    if minute:
        return int(minute.group(1))
    num = re.search(r'\d+', clean)
    if num:
        val = int(num.group(0))
        return val * 60 if val <= 6 else val
    return 60


def allocate_five_min_steps(total_min, ratios, core_idx, tie_priority=None):
    n = len(ratios)
    if not total_min or total_min <= 0:
        return [5] * n

    if total_min < 5 * n:
        mins = [max(1, round(total_min * r)) for r in ratios]
        diff = total_min - sum(mins)
        mins[core_idx] = max(1, mins[core_idx] + diff)
        return mins

    remainder_min = total_min % 5
    total_blocks = total_min // 5
    exact_blocks = [(total_min * r) / 5.0 for r in ratios]

    blocks = [1] * n
    remaining = total_blocks - n

    while remaining > 0:
        best_idx = core_idx
        best_score = float("-inf")
        for i in range(n):
            deficit = exact_blocks[i] - blocks[i]
            prio = tie_priority[i] if (tie_priority and len(tie_priority) == n) else (n if i == core_idx else n - i)
            score = deficit + prio * 1e-6
            if score > best_score:
                best_score = score
                best_idx = i
        blocks[best_idx] += 1
        remaining -= 1

    mins = [b * 5 for b in blocks]
    if remainder_min > 0:
        mins[core_idx] += remainder_min
    return mins


def calculate_step_durations(duration_str, is_flipped=True):
    total = parse_duration_to_minutes(duration_str)
    if is_flipped:
        s1, s2, s3, s4, s5 = allocate_five_min_steps(
            total,
            [0.03, 0.07, 0.10, 0.75, 0.05],
            3,
            [1, 3, 4, 5, 2],
        )
        return {
            "total": total,
            "step1": f"{to_khmer_number(s1)} នាទី",
            "step2": f"{to_khmer_number(s2)} នាទី",
            "step3": f"{to_khmer_number(s3)} នាទី",
            "step4": f"{to_khmer_number(s4)} នាទី",
            "step5": f"{to_khmer_number(s5)} នាទី",
        }
    else:
        s1, s2, s3, s4, s5 = allocate_five_min_steps(
            total,
            [0.05, 0.15, 0.60, 0.15, 0.05],
            2,
            [1, 3, 5, 4, 2],
        )
        return {
            "total": total,
            "step1": f"{to_khmer_number(s1)} នាទី",
            "step2": f"{to_khmer_number(s2)} នាទី",
            "step3": f"{to_khmer_number(s3)} នាទី",
            "step4": f"{to_khmer_number(s4)} នាទី",
            "step5": f"{to_khmer_number(s5)} នាទី",
        }


def detect_method_type(method):
    m = (method or "").lower()
    if "pjbl" in m or "project" in m or "បង្កើតគម្រោង" in m:
        return "pjbl"
    if "pbl" in m or "problem" in m or "ដោះស្រាយបញ្ហា" in m:
        return "pbl"
    if "ibl" in m or "inquiry" in m or "ស៊ើបអង្កេត" in m:
        return "ibl"
    if "5e" in m or "stem" in m or "រិះរក" in m:
        return "5e"
    if "socratic" in m or "សូក្រាត" in m:
        return "socratic"
    if "experimental" in m or "ពិសោធ" in m or "practical" in m:
        return "experimental"
    if "jigsaw" in m or "concept map" in m or "role-play" in m or "សហការ" in m or "collaborative" in m or "cooperative" in m:
        return "jigsaw"
    if "direct" in m or "ពន្យល់បង្ហាញ" in m or "i do" in m:
        return "direct"
    return "student_centered"


def build_techniques_alignment_prompt(techniques, is_flipped=False):
    if not techniques or not isinstance(techniques, list):
        return ""
    clean_techs = [str(t).strip() for t in techniques if str(t).strip()]
    if not clean_techs:
        return ""

    step2_techs, step3_techs, step4_techs, step5_techs = [], [], [], []
    for t in clean_techs:
        tl = t.lower()
        if any(k in tl for k in ("exit ticket", "reflection", "two stars")):
            step5_techs.append(t)
        elif any(k in tl for k in ("muddiest", "fist to five", "interactive quiz", "spaced retrieval", "retrieval", "brainstorming", "chat storm", "digital poll")):
            step2_techs.append(t)
        elif not is_flipped:
            # MoEYS 5-Step (Step 3 = 60% Core Lesson & HOTS Group Discussion, Step 4 = 15% Concise Reinforcement)
            if any(k in tl for k in ("gallery walk", "carousel", "mini-whiteboard", "peer feedback", "quiz")):
                step4_techs.append(t)
            else:
                step3_techs.append(t)
        else:
            step4_techs.append(t)

    if not is_flipped and not step3_techs and len(step4_techs) >= 2:
        step3_techs.append(step4_techs.pop(0))

    rules = [f"• 🔗 ខ្សែសង្វាក់យុទ្ធវិធីសរុប ({len(clean_techs)} យុទ្ធវិធី - ត្រូវបញ្ចូលឱ្យគ្រប់ ១០០% តាមលំដាប់)៖ {' ➔ '.join(clean_techs)}"]
    if step2_techs:
        rules.append(f"• ជំហានទី ២ ({'៧% ពិនិត្យស្វ័យសិក្សាពីផ្ទះ' if is_flipped else '១៥% រំលឹកមេរៀនចាស់'}): ត្រូវបញ្ជ្រាប [អនុវត្តយុទ្ធវិធី {' + '.join(step2_techs)}]។ (⚠️ ហាមដាច់ខាតដាក់ Exit Ticket នៅជំហានទី ២!)")
    if step3_techs:
        if is_flipped:
            rules.append(f"• ជំហានទី ៣ (១០% បំភ្លឺ & ប្រគល់បេសកកម្ម): ត្រូវបញ្ជ្រាប [អនុវត្តយុទ្ធវិធី {' ➔ '.join(step3_techs)}]។")
        else:
            rules.append(f"• ជំហានទី ៣ (៦០% មេរៀនថ្មី & ពិភាក្សាក្រុម HOTS ៧០% STT - CORE): ត្រូវបញ្ជ្រាប និងតភ្ជាប់យុទ្ធវិធីស្នូល [{' ➔ '.join(step3_techs)}] ក្នុងការពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ [ជំនាញ 4Cs]។")
    if step4_techs:
        if is_flipped:
            rules.append(f"• ជំហានទី ៤ (៧៥% CORE ACTIVE LEARNING): ត្រូវតភ្ជាប់យុទ្ធវិធីជាខ្សែសង្វាក់ [{' ➔ '.join(step4_techs)}] លើ Flipchart A0/ក្ដារឆ្នួន [ជំនាញ 4Cs]។")
        else:
            rules.append(f"• ជំហានទី ៤ (១៥% ពង្រឹងពុទ្ធិសង្ខេប): អនុវត្តយុទ្ធវិធីខ្លី [{' ➔ '.join(step4_techs)}] សមាមាត្រនឹងម៉ោង ១៥% (ហាមញាត់ការពិភាក្សាក្រុមធំទាំងអស់ចូលជំហាននេះ!)។")
    if step5_techs:
        rules.append(f"• ជំហានទី ៥ (៥% វាយតម្លៃ & កិច្ចការផ្ទះ): ត្រូវបញ្ជ្រាប [អនុវត្តយុទ្ធវិធី {' + '.join(step5_techs)}] សម្រាប់ឆ្លុះបញ្ចាំងចុងម៉ោង។")

    return "\n   - វិធានតម្រឹមយុទ្ធវិធីបង្រៀនគន្លឹះតាមជំហានគរុកោសល្យត្រឹមត្រូវ (Pedagogical Techniques Alignment & Cohesion):\n     " + "\n     ".join(rules)


def detect_subject_domain(subject):
    s = str(subject or "").lower()
    if re.search(r'គណិត|រូបវិទ្យា|គីមី|ជីវវិទ្យា|ផែនដី|ព័ត៌មានវិទ្យា|វិទ្យាសាស្ត្រ|កុំព្យូទ័រ|math|physic|chem|bio|earth|science|ict|computer|stem|coding|algebra|geometry|calculus', s):
        return "stem"
    if re.search(r'ភាសា|អក្សរសាស្ត្រ|អង់គ្លេស|បារាំង|ខ្មែរ|khmer|english|french|literature|grammar|reading|writing|language', s):
        return "language"
    if re.search(r'កសិកម្ម|គេហវិទ្យា|សិល្បៈ|អប់រំកាយ|កីឡា|តន្ត្រី|គំនូរ|agriculture|home econ|art|music|physical|sport|craft|vocational', s):
        return "practical"
    return "social"


def build_subject_pedagogical_framing(subject, techniques=None, duration="", is_flipped=False):
    clean_subject = str(subject or "ទូទៅ").strip() or "ទូទៅ"
    domain = detect_subject_domain(clean_subject)
    total_min = parse_duration_to_minutes(duration)
    ratio_str = "៣% - ៧% - ១០% - ៧៥% - ៥%" if is_flipped else "៥% - ១៥% - ៦០% - ១៥% - ៥%"
    tpl_label = "ថ្នាក់រៀនត្រឡប់ (Flipped Classroom)" if is_flipped else "កិច្ចតែងការស្តង់ដារក្រសួង (MoEYS 5-Step)"
    tech_list = " ➔ ".join(str(t) for t in (techniques or []) if str(t).strip()) or "Think-Pair-Share ➔ Gallery Walk ➔ Exit Ticket 3-2-1"

    if domain == "stem":
        domain_rules = f"""• 🔬 ស៊ុមឯកទេសវិទ្យាសាស្ត្រ (STEM Cognitive Framing - «{clean_subject}»):
     - រាល់ខ្លឹមសារក្នុងជួរឈរ «ខ្លឹមសារមេរៀន» ត្រូវតែសុក្រឹត ១០០% មានរូបមន្តជាក់លាក់, លំហាត់គណនាជាលេខ (Worked Numerical Examples), ដំណោះស្រាយមួយជំហានម្តងៗ, ខ្នាតរង្វាស់ត្រឹមត្រូវ (SI Units), ឬទិន្នន័យពិសោធន៍ជាក់ស្តែង!
     - ហាមដាច់ខាតសរសេរតែពាក្យទ្រឹស្តីទូទៅដោយគ្មានរូបមន្ត ឬគ្មានលេខគណនាជាក់ស្តែង។
     - យុទ្ធវិធី [{tech_list}] ត្រូវរលាយចូលជាសកម្មភាពគណនា, ពិសោធន៍, ផ្ទៀងផ្ទាត់សម្មតិកម្ម, និងវិភាគកំហុសលម្អៀង (Error Analysis) ពិតប្រាកដនៃមុខវិជ្ជា «{clean_subject}»។"""
    elif domain == "language":
        domain_rules = f"""• 📖 ស៊ុមឯកទេសភាសា និងអក្សរសាស្ត្រ (Language & Literature Framing - «{clean_subject}»):
     - រាល់ខ្លឹមសារក្នុងជួរឈរ «ខ្លឹមសារមេរៀន» ត្រូវតែមានអត្ថបទគំរូ/សម្រង់ឃ្លាឃ្លោងជាក់ស្តែង, ពាក្យគន្លឹះ (Vocabulary) ព្រមទាំងអត្ថន័យ, ទម្រង់វេយ្យាករណ៍ និងឧទាហរណ៍ប្រយោគត្រឹមត្រូវ ១០០%។
     - ត្រូវបញ្ជ្រាបបំណិនភាសាទាំង ៤ (ស្តាប់, និយាយ, អាន, សរសេរ) និងការវិភាគអត្ថន័យ/តម្លៃអប់រំ។
     - យុទ្ធវិធី [{tech_list}] ត្រូវរលាយចូលជាសកម្មភាពវិភាគអត្ថបទ, តែងសេចក្តីខ្លី, ដើរតួសន្ទនា, និងការកែសម្រួលសំណេរគ្នាទៅវិញទៅមក (Peer Editing) នៃមុខវិជ្ជា «{clean_subject}»។"""
    elif domain == "practical":
        domain_rules = f"""• 🛠️ ស៊ុមឯកទេសអនុវត្ត និងវិជ្ជាជីវៈ (Practical & Arts Framing - «{clean_subject}»):
     - រាល់ខ្លឹមសារក្នុងជួរឈរ «ខ្លឹមសារមេរៀន» ត្រូវតែបង្ហាញជំហានបច្ចេកទេសជាក់ស្តែង (Step-by-Step Procedures), វិធានសុវត្ថិភាព (Safety Rules), និងលក្ខណៈវិនិច្ឆ័យគុណភាពស្នាដៃ/កាយវិការ។
     - យុទ្ធវិធី [{tech_list}] ត្រូវរលាយចូលជាការបង្ហាញគំរូ, ការហ្វឹកហាត់ផ្ទាល់ដៃតាមស្ថានីយ, និងការវាយតម្លៃស្នាដៃផ្ទាល់។"""
    else:
        domain_rules = f"""• 🌍 ស៊ុមឯកទេសវិទ្យាសាស្ត្រសង្គម និងគរុកោសល្យ (Social Sciences & Humanities Framing - «{clean_subject}»):
     - រាល់ខ្លឹមសារក្នុងជួរឈរ «ខ្លឹមសារមេរៀន» ត្រូវតែមានអំណះអំណាងប្រវត្តិសាស្ត្រ/ភូមិសាស្ត្រ/សង្គមជាក់លាក់, ការវិភាគហេតុ និងផល (Cause & Effect), ករណីសិក្សាជាក់ស្តែងក្នុងបរិបទកម្ពុជា, និងការឆ្លុះបញ្ចាំងសីលធម៌/តម្លៃសង្គម។
     - យុទ្ធវិធី [{tech_list}] ត្រូវរលាយចូលជាការវិភាគប្រភពឯកសារ, ការសួរដេញដោលទស្សនៈ (Debate / Socratic Dialogue), ការជជែករកដំណោះស្រាយសង្គម, និងការឆ្លុះបញ្ចាំងគុណតម្លៃនៃមុខវិជ្ជា «{clean_subject}»។"""

    if total_min > 135:
        pacing_rule = f"• ⏱️ កម្រិតជម្រៅវិធីសាស្ត្រសម្រាប់ ៣ ម៉ោង ({total_min} នាទី — Deep Immersion / STEM / PjBL): សិស្សចុះពិសោធន៍ជាក់ស្តែង, សាងសង់គំរូ Prototype / Flipchart A0, តស៊ូមតិដេញដោល និងវាយតម្លៃតាម Rubric (រួមបញ្ចូល Brain Break សម្រាក ៥ នាទី នៅពាក់កណ្តាលម៉ោង)។"
    elif total_min > 75:
        pacing_rule = f"• ⏱️ កម្រិតជម្រៅវិធីសាស្ត្រសម្រាប់ ២ ម៉ោង ({total_min} នាទី — Full Methodology Cycle): ដំណើរការវដ្តពេញលេញនៃវិធីសាស្ត្របង្រៀន (តាំងពីបង្កើតសម្មតិកម្ម/វិភាគបញ្ហា រហូតដល់តេស្តលទ្ធផល និងឆ្លុះបញ្ចាំង រួមទាំង Brain Break ២-៣ នាទី)។"
    else:
        pacing_rule = f"• ⏱️ កម្រិតជម្រៅវិធីសាស្ត្រសម្រាប់ ១ ម៉ោង ({total_min} នាទី — Focused Inquiry): វិធីសាស្ត្រខ្នាតបង្រួម ផ្ដោតលើបញ្ហា ឬគោលគំនិតគន្លឹះតែ ១ គត់ឱ្យច្បាស់លាស់ និងស៊ីជម្រៅ។"

    return f"""
═══════════════════════════════════════════════════
🎯 SUBJECT-SPECIFIC COGNITIVE FRAMING & 4-LAYER ALIGNMENT («{clean_subject}»):
═══════════════════════════════════════════════════
• តួនាទីឯកទេស៖ អ្នកជាអ្នកជំនាញគរុកោសល្យជាន់ខ្ពស់ និងជាគ្រូឧទ្ទេសឯកទេសមុខវិជ្ជា «{clean_subject}»។ អ្នកត្រូវរៀបចំកិច្ចតែងការប្រភេទ «{tpl_label}» រយៈពេល «{duration}» ({total_min} នាទី, សមាមាត្រ {ratio_str}) ដោយបត់បែនតាមលក្ខណៈពិសេសនៃមុខវិជ្ជា «{clean_subject}» ១០០%។
{domain_rules}
{pacing_rule}"""


def build_hots_discussion_rule(is_en=False, is_bd=False, is_flipped=False):
    """Build shared HOTS >= 70% group discussion questioning rubric instructions."""
    placement_note = ""
    if is_bd:
        target_section = "Stage 1 Essential Questions & Stage 3 Explore/Reflect Group Discussions" if is_en else "សំណួរគន្លឹះដំណាក់កាលទី ១ និងការពិភាក្សាក្រុមដំណាក់កាលទី ៣"
    elif is_flipped:
        target_section = "Group Discussion Activities strictly in Step 4 (75% Core Active Learning)" if is_en else "សកម្មភាពពិភាក្សាជាក្រុមស្នូលក្នុង **ជំហានទី ៤ (៧៥% Core Active Learning)**"
        placement_note = (
            "\nCRITICAL STEP PLACEMENT (FLIPPED CLASSROOM): Keep Step 3 (10%) STRICTLY BRIEF (5-10 min mini-synthesis + mission handover ONLY). NEVER put the 3–4 HOTS group discussion questions, Think-Pair-Share, or full Q&A into Step 3 — place ALL of them inside **Step 4 (75%)** where 75-80% of class time takes place!"
            if is_en
            else "\n⚠️ ការបែងចែកជំហានដាច់ខាត (FLIPPED CLASSROOM): ជំហានទី ៣ (១០%) ត្រូវរក្សាឱ្យខ្លីបំផុត (សង្ខេបទ្រឹស្តីស្នូល ៥-១០ នាទី + ប្រគល់បេសកកម្មក្រុមប៉ុណ្ណោះ) — **ហាមដាច់ខាតដាក់សំណួរពិភាក្សាក្រុម ៣–៤ សំណួរ ចូលក្នុងជំហានទី ៣**! រាល់សំណួរពិភាក្សាក្រុម HOTS, Think-Pair-Share, ចម្លើយគំរូ និងសំណួរជំនួយគ្រូទាំងអស់ ត្រូវដាក់នៅក្នុង **ជំហានទី ៤ (៧៥%)** ទាំងស្រុង!"
        )
    else:
        target_section = "Group Discussion Activities strictly in Step 3 (60% Core New Lesson)" if is_en else "សកម្មភាពពិភាក្សាជាក្រុមស្នូលក្នុង **ជំហានទី ៣ (៦០% មេរៀនថ្មី)**"
        placement_note = (
            "\nCRITICAL STEP PLACEMENT (MoEYS 5-STEP 5%-15%-60%-15%-5%): Step 3 (60%) is the MAIN core learning step — place ALL core theory/definitions, the 3–4 HOTS group discussion questions (>= 70%), Think-Pair-Share, collaborative group work, and 3-column 1-to-1 aligned answers STRICTLY inside **Step 3 (60%)** (organized into timed sub-phases when Step 3 >= 45 min)! Keep **Step 4 (15% Reinforcement)** focused and realistically scoped for 15% of class time (concise reinforcement exercise, brief group sharing/Gallery Walk, or formative check — NEVER cram heavy group discussion into Step 4)!"
            if is_en
            else "\n⚠️ ការបែងចែកជំហានដាច់ខាត (MoEYS ៥ ជំហាន — ៥%-១៥%-៦០%-១៥%-៥%): **ជំហានទី ៣ (៦០%)** គឺជាជំហានស្នូលវែងជាងគេ — រាល់ការពន្យល់ទ្រឹស្តីស្នូល សំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ (≥៧០%) Think-Pair-Share ការសរសេររួមគ្នា និងការតម្រឹមចម្លើយ ៣ ជួរឈរ ត្រូវដាក់នៅក្នុង **ជំហានទី ៣ (៦០%)** ទាំងស្រុង (បែងចែកដំណាក់កាលរងឱ្យច្បាស់បើម៉ោង ≥ ៤៥ នាទី)! ឯ **ជំហានទី ៤ (១៥% ពង្រឹងពុទ្ធិ)** ត្រូវរក្សាឱ្យខ្លីខ្លឹមសមាមាត្រនឹងម៉ោង ១៥% សម្រាប់តែលំហាត់ពង្រឹងពុទ្ធិខ្លី ឬការបង្ហាញសង្ខេប/ផ្ដល់មតិប៉ុណ្ណោះ (**ហាមដាច់ខាតញាត់សកម្មភាពពិភាក្សាក្រុមធំទាំងអស់ចូលជំហានទី ៤!**)"
        )

    if is_en:
        return f"""
═══════════════════════════════════════════════════
🧠 GROUP DISCUSSION QUESTIONING STANDARD (>= 70% HOTS & REVISED BLOOM'S RUBRIC):
═══════════════════════════════════════════════════
Apply ALL 4 criteria cleanly in {target_section}:{placement_note}
1. >= 70% HOTS Balance: Focus group discussions on 3–4 rich questions where AT LEAST 70% (e.g., 3/4 or 2–3/3) demand Higher-Order Thinking (Analyze, Evaluate, Create/Synthesize), with at most 1 foundational/application (LOTS) question as initial scaffolding. (If uploaded slides specify questions, include them all and elevate authored prompts to >= 70% HOTS.)
2. Bloom's Action Verb Accuracy: Use true cognitive-demand verbs (Analyze: analyze, compare, contrast, identify root causes; Evaluate: evaluate, justify, critique with evidence; Create: design, propose new solutions, formulate) — NEVER mask rote recall under HOTS verbs.
3. Constructive Alignment & Teacher Scaffolding: Every discussion question MUST align 100% with the Lesson Objectives and core content. Include brief 1–2 min individual thinking before group sharing (Think-Pair-Share), 1 short probing question cue for stuck groups in teacherActivity, and concise expected key points/answers in contentSummary & studentActivity.
4. Question Clarity & Clean Format: Write clear, open-ended questions requiring reasoning/evidence ("Why...?", "How...?") tied to real classroom/life context — NEVER write Yes/No closed questions. CRITICAL FORMATTING: NEVER insert Bloom tags like [Analyze], [Evaluate], or [Create] into the printed question text; keep all lesson plan text clean and official.
5. Concise Actionable Teacher & Student Activities (Left & Right Columns): Keep BOTH teacherActivity and studentActivity as short, punchy action-oriented bullets (1 concise line per action, e.g., "• Teacher opens Google Meet & checks attendance", "• Students join Google Meet & check in"). NEVER write verbose filler (device/hardware/internet speed, long UI button instructions) — keep full discussion questions intact inside "..." (each on its own line «1. ...», «2. ...») and concise expected student answers ("- Question 1: ...", "- Question 2: ...") matched 1-to-1 on separate lines for clean horizontal table alignment."""

    return f"""
═══════════════════════════════════════════════════
🧠 ស្តង់ដារសំណួរពិភាក្សាជាក្រុម (HOTS >= 70% & រូប៊ិកគុណភាព ៤ ចំណុច):
═══════════════════════════════════════════════════
គ្រប់{target_section} ត្រូវអនុវត្តឱ្យបានម៉ឺងម៉ាត់តាមគោលការណ៍ទាំង ៤ ខាងក្រោម៖{placement_note}
១. សមាមាត្រសំណួរ HOTS >= ៧០% (HOTS Balance): កំណត់សំណួរពិភាក្សាក្រុមត្រឹម ៣–៤ សំណួរស៊ីជម្រៅ (សមាមាត្រពេល ១០–១៥ នាទី) ដែលក្នុងនោះ **យ៉ាងតិច ៧០%** (ឧ. ៣ ក្នុង ៤ សំណួរ ឬ ២-៣ ក្នុង ៣ សំណួរ) ត្រូវជាកម្រិត **HOTS (វិភាគ វាយតម្លៃ បង្កើត/សំយោគ)** និងអនុញ្ញាតត្រឹម ១ សំណួរកម្រិត LOTS/អនុវត្ត ដើម្បីជាជណ្តើរចាប់ផ្តើម។ (បើឯកសារបញ្ចូលមានសំណួរស្រាប់ ត្រូវស្រង់យកទាំងអស់ និងកែសម្រួល/បន្ថែមសំណួរដែលបង្កើតថ្មីឱ្យគ្រប់ >= ៧០% HOTS)។
២. ភាពសុក្រឹតនៃកិរិយាសព្ទប្ល៊ូម (Revised Bloom's Verb Accuracy): ប្រើកិរិយាសព្ទសកម្មត្រឹមត្រូវដែលទាមទារការគិតស៊ីជម្រៅពិត (មិនមែនគ្រាន់តែចម្លងពីសៀវភៅ)៖
   • វិភាគ: វិភាគ, ប្រៀបធៀប, បែងចែកភាពខុសគ្នា, ស្វែងរកមូលហេតុ, បង្ហាញទំនាក់ទំនង
   • វាយតម្លៃ: វាយតម្លៃ, វិនិច្ឆ័យ, ថ្លឹងថ្លែងគុណសម្បត្តិ-គុណវិបត្តិ, ផ្តល់ហេតុផលគាំទ្រ, រិះគន់ស្ថាបនា
   • បង្កើត/សំយោគ: បង្កើត, រចនា, រៀបចំផែនការ, ស្នើដំណោះស្រាយថ្មី, កែច្នៃ
៣. ភាពស៊ីសង្វាក់នឹងមេរៀន & គន្លឹះសម្របសម្រួល (Alignment & Scaffolding): រាល់សំណួរត្រូវឆ្លើយតប ១០០% នឹងវត្ថុបំណង និងខ្លឹមសារមេរៀន។ ក្នុងប្រអប់ [សកម្មភាពគ្រូ] ត្រូវបញ្ជាក់ការទុកពេលគិតជាបុគ្គល ១-២ នាទីមុនពិភាក្សាក្រុម (Think-Pair-Share) ព្រមទាំងភ្ជាប់ **«សំណួរជំនួយ»** ខ្លី ១ ពេលសិស្សជាប់គាំង; ក្នុងប្រអប់ [ខ្លឹមសារ] ត្រូវមានចម្លើយគំរូ និងគន្លឹះតម្រង់ទិសគ្រូគ្រប់លេខរៀង; និងក្នុង [សកម្មភាពសិស្ស] ត្រូវមានចម្លើយរំពឹងទុកសង្ខេបខ្លីៗ។
៤. ភាពច្បាស់លាស់ & រក្សាទម្រង់ផ្លូវការស្អាត (Clarity & Clean Format): ប្រើភាសាខ្មែរខ្លី ច្បាស់ ផ្សារភ្ជាប់បរិបទថ្នាក់រៀន/សង្គមពិត។ **ហាមដាច់ខាត** សំណួរបិទដែលឆ្លើយត្រឹម «បាទ/ចាស» ឬ «ទេ» (ត្រូវបើកចំហឱ្យបញ្ចេញហេតុផល ភស្តុតាង)។ **⚠️ វិធានទម្រង់ស្អាត៖ ហាមដាច់ខាតសរសេរស្លាក [...] ដូចជា [វិភាគ] [វាយតម្លៃ] ឬ [បង្កើត] ជាប់នឹងសំណួរក្នុងតារាងកិច្ចតែងការ — រក្សាទម្រង់សំណួរផ្លូវការស្អាតសម្រាប់ Print និង Export Word!**
៥. សកម្មភាពគ្រូ-សិស្សសង្ខេបខ្លីៗ & តម្រឹមជួរដេកស្មើគ្នា ១-ទល់-១ (Concise Bullets & Row-by-Row Alignment): រាល់ចំណុចក្នុងប្រអប់ [សកម្មភាពគ្រូ] និង [សកម្មភាពសិស្ស] ត្រូវសរសេរជា **ចំណុចគោលខ្លីៗ ១ បន្ទាត់ច្បាស់ៗ ស្រឡះល្អ** (ឧ. «• គ្រូបើក Google Meet និងពិនិត្យវត្តមាន», «• សិស្សចូល Google Meet និងកត់ត្រាវត្តមាន»)។ **ហាមសរសេររាយរ៉ាប់វែងអន្លាយ** (ទូរស័ព្ទ កុំព្យូទ័រ អ៊ីនធឺណិត កាសស្តាប់ Headset ឬរបៀបចុចប៊ូតុង)។ សម្រាប់សំណួរពិភាក្សា សូមបំបែកម្តង ១ បន្ទាត់ដូចគ្នាទាំង ៣ ជួរឈរ (ជួរគ្រូ៖ «១. ...?», «២. ...?» រួចដាក់សកម្មភាពបិទ/សំណួរជំនួយខាងក្រោម; ជួរខ្លឹមសារ៖ «• ចម្លើយទី១៖ ...», «• ចម្លើយទី២៖ ...»; ជួរសិស្ស៖ «- សំណួរទី១៖ ...», «- សំណួរទី២៖ ...» រួចដាក់សកម្មភាពបិទខាងក្រោម) ដើម្បីឱ្យរត់ជួរដេកស្មើគ្នា ១០០%!"""


def get_method_pedagogical_prompt(method, is_flipped, is_bd, lesson_title="", techniques=None):
    method_type = detect_method_type(method)
    method_name = method or "សិស្សមជ្ឈមណ្ឌល (Student-Centered Approach)"
    title_str = f"នៃ «{lesson_title}»" if lesson_title else ""
    tech_block = build_techniques_alignment_prompt(techniques, is_flipped)

    if is_flipped:
        if method_type == "pbl":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «ការពិភាក្សាជាក្រុម និងការដោះស្រាយបញ្ហា (Problem-Based Learning - PBL)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
   - ដោយសារទ្រឹស្តីគោលសិស្សបានមើលវីដេអូរៀនមុនម៉ោងរួចហើយ ដំណើរការក្នុងថ្នាក់ត្រូវផ្តោត ១០០% លើការដោះស្រាយបញ្ហាជាក់ស្តែង (Real-World Problem Scenario)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំបរិយាកាសសិក្សា។
     • ជំហានទី ២ (៧%): ពិនិត្យការយល់ដឹងពីផ្ទះ ស្រាយចម្ងល់ Muddiest Points និងភ្ជាប់ទ្រឹស្តីទៅនឹងបញ្ហាប្រឈមក្នុងសង្គម/វិជ្ជាជីវៈ។
     • ជំហានទី ៣ (១០%): គ្រូសង្ខេបទ្រឹស្តីស្នូលរហ័ស ៥-១០ នាទី បំភ្លឺចម្ងល់ និងប្រគល់ «សន្លឹកបេសកកម្មដោះស្រាយបញ្ហា (Problem Challenge Scenario)» ជាក់ស្តែង{title_str} (ហាមដាក់សំណួរពិភាក្សាក្រុមវែងក្នុងជំហាននេះ)។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ត្រូវរៀបចំជា ៤ ដំណាក់កាល PBL យ៉ាងច្បាស់លាស់៖
       + ដំណាក់កាល ១ (ការពិភាក្សាក្រុម HOTS & វិភាគបញ្ហា): គ្រូចោទសំណួរពិភាក្សាក្រុម ៣–៤ សំណួរ HOTS, សិស្សប្រើ Think-Pair-Share វិភាគសេណារីយ៉ូបញ្ហា កំណត់ឫសគល់ និងទិន្នន័យចាំបាច់ [ការគិតស៊ីជម្រៅ]
       + ដំណាក់កាល ២ (បង្កើតសម្មតិកម្ម & ដំណោះស្រាយច្នៃប្រឌិត): សហការរៀបចំយុទ្ធសាស្ត្រដោះស្រាយ និងសរសេរផែនការសកម្មភាពលើផ្ទាំង Flipchart A0 [ការសហការ & ភាពច្នៃប្រឌិត]
       + ដំណាក់កាល ៣ (ការពារដំណោះស្រាយ & ដេញដោល): តំណាងក្រុមឡើងការពារដំណោះស្រាយ ឆ្លើយតបសំណួរជំទាស់ពីក្រុមដទៃ [ការប្រាស្រ័យទាក់ទង]
       + ដំណាក់កាល ៤ (វាយតម្លៃ & សំយោគក្បួន): វាយតម្លៃដំណោះស្រាយតាម Rubric ៤ កម្រិត និងគ្រូជួយសំយោគក្បួនដោះស្រាយរួមថ្នាក់
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 ឆ្លុះបញ្ចាំងពីដំណោះស្រាយបញ្ហា និងកិច្ចការស្រាវជ្រាវបន្ត។"""
        elif method_type == "pjbl":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «វិធីសាស្ត្របង្កើតគម្រោង (Project-Based Learning - PjBL)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំក្រុមការងារ។
     • ជំហានទី ២ (៧%): ត្រួតពិនិត្យការយល់ដឹងពីផ្ទះ ភ្ជាប់គំនិតមូលដ្ឋានទៅនឹងបញ្ហាជាក់ស្តែងដែលត្រូវផលិតគម្រោង។
     • ជំហានទី ៣ (១០%): គ្រូប្រគល់ប្រធានបទគម្រោង (Driving Question & Project Challenge) និងកំណត់គោលដៅលទ្ធផលជាក់ស្តែង{title_str}។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): សហការផលិត និងការពារគម្រោង៖
       + ដំណាក់កាល ១: បែងចែកតួនាទី និងរៀបចំផែនការសកម្មភាពគម្រោង (Action Plan & Milestones)
       + ដំណាក់កាល ២: សហការស្រាវជ្រាវ និងផលិតលទ្ធផលគម្រោងជាក់ស្តែង (Artifact / Prototype)
       + ដំណាក់កាល ៣: បទបង្ហាញការពារស្នាដៃគម្រោង និងឆ្លើយតបសំណួររិះគន់ស្ថាបនា (Critique & Defense)
       + ដំណាក់កាល ៤: វាយតម្លៃគម្រោងតាម Rubric និងការឆ្លុះបញ្ចាំងពីការរៀនសូត្រ
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 និងការបញ្ចប់របាយការណ៍គម្រោង។"""
        elif method_type == "ibl":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «វិធីសាស្ត្ររិះរក និងស៊ើបអង្កេត (Inquiry-Based Learning - IBL)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំសម្ភារស៊ើបអង្កេត។
     • ជំហានទី ២ (៧%): ពិនិត្យការយល់ដឹងពីផ្ទះ ចោទសួរសំណួរដាស់ការចង់ដឹង និងបង្កើតសំណួរស៊ើបអង្កេតរួម (Inquiry Question)។
     • ជំហានទី ៣ (១០%): បង្កើតសម្មតិកម្ម និងផ្តល់ធនធាន/ទិន្នន័យសម្រាប់ស៊ើបអង្កេត{title_str}។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ដំណើរការស៊ើបអង្កេតស៊ីជម្រៅ៖
       + ដំណាក់កាល ១: ក្រុមសិស្សប្រមូល និងវិភាគទិន្នន័យ/ភស្តុតាងជាក់ស្តែង [ការគិតស៊ីជម្រៅ]
       + ដំណាក់កាល ២: ផ្ទៀងផ្ទាត់សម្មតិកម្ម និងទាញសេចក្តីសន្និដ្ឋានដោយផ្អែកលើភស្តុតាង
       + ដំណាក់កាល ៣: បង្ហាញលទ្ធផលស៊ើបអង្កេត និងដេញដោលតម្លាភាពនៃទិន្នន័យ [ការប្រាស្រ័យទាក់ទង]
       + ដំណាក់កាល ៤: សំយោគរបកគំហើញរួម និងវាយតម្លៃតាម Rubric
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 និងសំណួរស៊ើបអង្កេតពង្រីក។"""
        elif method_type == "socratic":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «វិធីសាស្ត្រសួរដេញដោលតាមបែបសូក្រាត (Socratic / Inquiry Questioning)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំរង្វង់សូក្រាត (Seminar Circle)។
     • ជំហានទី ២ (៧%): ពិនិត្យសំណួរស្ទង់ និងដោះស្រាយ Muddiest Points ពីការមើលវីដេអូ។
     • ជំហានទី ៣ (១០%): គ្រូចោទសំណួរទស្សនវិជ្ជា/សំណួរគន្លឹះចំហកម្រិតខ្ពស់ (Essential Dilemma Question){title_str}។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): សិក្ខាសាលាសូក្រាត (Socratic Seminar)៖
       + ដំណាក់កាល ១ (Think-Pair-Share): ពិចារណាជាបុគ្គល រួចពិភាក្សាជាដៃគូដើម្បីរៀបចំទឡ្ហីករណ៍
       + ដំណាក់កាល ២ (Socratic Dialogue): ដេញដោលទស្សនៈរួមថ្នាក់ សួរបក និងការពារគំនិតដោយផ្អែកលើភស្តុតាង [ការគិតស៊ីជម្រៅ]
       + ដំណាក់កាល ៣: វិភាគរកចំណុចស្រប និងចំណុចខុសគ្នា (Dialectic Synthesis)
       + ដំណាក់កាល ៤: សំយោគក្របខណ្ឌទ្រឹស្តីរួម និងឆ្លុះបញ្ចាំងពីការផ្លាស់ប្តូរការយល់ឃើញ
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 ឆ្លុះបញ្ចាំងពីទស្សនៈផ្ទាល់ខ្លួន។"""
        elif method_type == "experimental":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «វិធីសាស្ត្រពិសោធន៍ និងអនុវត្តជាក់ស្តែង (Experimental Method)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងពិនិត្យឧបករណ៍ពិសោធន៍។
     • ជំហានទី ២ (៧%): ពិនិត្យទ្រឹស្តី និងគោលការណ៍សុវត្ថិភាពពិសោធន៍ដែលបានរៀនតាមវីដេអូ។
     • ជំហានទី ៣ (១០%): ណែនាំឧបករណ៍ពិសោធន៍ និងកំណត់សម្មតិកម្ម{title_str}។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ប្រតិបត្តិការពិសោធន៍ជាក្រុម៖
       + ដំណាក់កាល ១: ដំឡើង និងដំណើរការពិសោធន៍ជាក់ស្តែងតាមក្រុម
       + ដំណាក់កាល ២: កត់ត្រាទិន្នន័យ វាស់វែង និងគូសក្រាហ្វិក/តារាងលទ្ធផល
       + ដំណាក់កាល ៣: វិភាគកំហុសលម្អៀង (Error Analysis) និងផ្ទៀងផ្ទាត់សម្មតិកម្ម
       + ដំណាក់កាល ៤: បូកសរុប និងការពារលទ្ធផលពិសោធន៍តាមក្រុម
     • ជំហានទី ៥ (៥%): សម្អាតឧបករណ៍ និងសរសេររបាយការណ៍សង្ខេប Exit Ticket។"""
        elif method_type in ("jigsaw", "cooperative"):
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «វិធីសាស្ត្រសហការកម្រិតខ្ពស់ (Jigsaw / Cooperative Learning)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
   - រៀបចំដំណើរការក្នុងថ្នាក់ដោយប្រើបច្ចេកទេស Jigsaw និងផែនទីគំនិតឱ្យមានអន្តរកម្មកម្រិតខ្ពស់បំផុត៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំតុក្រុម។
     • ជំហានទី ២ (៧%): ពិនិត្យលទ្ធផល Pre-Test ស្រាយចម្ងល់ Muddiest Points និងផ្ទៀងផ្ទាត់ចំណេះដឹងជាមូលដ្ឋាន។
     • ជំហានទី ៣ (១០%): គ្រូសង្ខេបខ្លឹមសារស្នូលរហ័ស បែងចែកសិស្សជា «ក្រុមដើម (Home Groups)» និងប្រគល់ប្រធានបទរងទៅកាន់ «ក្រុមអ្នកជំនាញ (Expert Groups)»{title_str}។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ត្រូវរៀបចំជា ៤ ដំណាក់កាលសហការស៊ីជម្រៅ៖
       + ដំណាក់កាល ១ (ក្រុមអ្នកជំនាញពិភាក្សាសំណួរ HOTS & ស្រាវជ្រាវស៊ីជម្រៅ): គ្រូដាក់សំណួរពិភាក្សាក្រុម ៣–៤ សំណួរ HOTS ឱ្យ Expert Groups ប្រជុំវិភាគឯកសារ ស្វែងយល់ផ្នែកជំនាញ និងរៀបចំយុទ្ធសាស្ត្របង្រៀនបន្ត [ការគិតស៊ីជម្រៅ]
       + ដំណាក់កាល ២ (ត្រឡប់ទៅក្រុមដើមដើម្បីបង្រៀនគ្នា - Jigsaw Sharing): សមាជិកត្រឡប់ទៅ Home Groups វិញ បង្រៀនគ្នាទៅវិញទៅមកលើគ្រប់ផ្នែកនៃមេរៀន [ការប្រាស្រ័យទាក់ទង & សហការ]
       + ដំណាក់កាល ៣ (សំយោគគំនិតរួមលើ Concept Map / Flipchart): ក្រុមដើមរួមគ្នាចងក្រងជា «ផែនទីគំនិតរួម (Comprehensive Concept Map)» ឬសេណារីយ៉ូ Role-Play [ភាពច្នៃប្រឌិត]
       + ដំណាក់កាល ៤ (Gallery Walk & វាយតម្លៃគ្នាទៅវិញទៅមក): ដើរទស្សនាស្នាដៃក្រុមដទៃ ផ្តល់ Feedback និងវាយតម្លៃតាម Rubric
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 សង្ខេបចំណេះដឹងពីក្រុមអ្នកជំនាញ និងកិច្ចការផ្ទះ។"""
        elif method_type == "5e":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «ការរិះរក និងពិសោធន៍ តាមបែប 5E (Inquiry-based / STEM)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
   - ត្រូវរៀបចំដំណាក់កាលទាំង ៥ នៃ 5E ឱ្យឆ្លុះបញ្ចាំងយ៉ាងច្បាស់ក្នុង ៥ ជំហាន៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំបរិយាកាសសិក្សា STEM។
     • ជំហានទី ២ (៧%): ផ្សារភ្ជាប់ដំណាក់កាល Engage (ឈានចូល & បំផុសចំណាប់អារម្មណ៍ តាមរយៈលទ្ធផល Pre-Test QCM & ដោះស្រាយ Muddiest Points ពីផ្ទះ)
     • ជំហានទី ៣ (១០%): ផ្សារភ្ជាប់ដំណាក់កាល Explore (រុករក & ពិសោធន៍ តាមសន្លឹកបេសកកម្ម Challenge Scenario / ឧបករណ៍ពិសោធន៍ STEM{title_str})
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ផ្សារភ្ជាប់ដំណាក់កាល Explain & Elaborate៖
       + Explain: ក្រុមនីមួយៗពន្យល់ និងការពារទិន្នន័យ/របកគំហើញដែលបានរកឃើញ គ្រូបូកសរុបគោលការណ៍គន្លឹះ
       + Elaborate: សិស្សយកចំណេះដឹងទៅពង្រីកអនុវត្តដោះស្រាយបញ្ហាប្រឈមថ្មី (Transfer of Learning) លើផ្ទាំង Flipchart A0
     • ជំហានទី ៥ (៥%): ផ្សារភ្ជាប់ដំណាក់កាល Evaluate (វាយតម្លៃសមត្ថភាព តាមរយៈ Exit Ticket 3-2-1, Rubric និង Post-Test)។"""
        elif method_type == "direct":
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «ការពន្យល់បង្ហាញ និងអនុវត្តជាក់ស្តែង (Direct Instruction / I Do - We Do - You Do)» ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
   - ដោយសារដំណាក់កាល "I Do" (ការពន្យល់ទ្រឹស្តីមូលដ្ឋាន) សិស្សបានរៀនតាមវីដេអូមុនម៉ោងរួចហើយ ម៉ោងក្នុងថ្នាក់ត្រូវប្រែក្លាយទៅជា "Advanced We Do" និង "Intensive You Do (៧៥%)"៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំសណ្ដាប់ធ្នាប់។
     • ជំហានទី ២ (៧%): ត្រួតពិនិត្យ Pre-Test ស្រាយចម្ងល់ Muddiest Points និងធ្វើ Mini-Modeling (I Do បំភ្លឺចំណុចពិបាកបំផុត ២-៣ នាទី)។
     • ជំហានទី ៣ (១០%): ដំណាក់កាល Guided Practice (We Do) គ្រូនាំសិស្សអនុវត្តគំរូលំហាត់គន្លឹះរួមគ្នា ១–២ លំហាត់ខ្លីៗ ដើម្បីពង្រឹងក្បួនខ្នាត{title_str} និងប្រគល់បេសកកម្មក្រុម។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): ដំណាក់កាល Intensive Independent & Collaborative Practice (You Do)៖
       + ដំណាក់កាល ១ (អនុវត្តជាគូ): សិស្សដោះស្រាយលំហាត់កម្រិតមធ្យមជាដៃគូ និងត្រួតពិនិត្យចម្លើយគ្នាទៅវិញទៅមក
       + ដំណាក់កាល ២ (អនុវត្តកម្រិតខ្ពស់ជាក្រុម): ដោះស្រាយលំហាត់ស្មុគស្មាញ ឬស្ថានភាពអនុវត្តជាក់ស្តែងលើ Flipchart A0 [ការដោះស្រាយបញ្ហា]
       + ដំណាក់កាល ៣ (បង្ហាញលទ្ធផល & ពិនិត្យកែកំហុស): ឡើងបង្ហាញដំណោះស្រាយលើក្តារខៀន គ្រូនិងសិស្សពិនិត្យកំហុសទូទៅ (Error Analysis)
       + ដំណាក់កាល ៤ (ស្វ័យវាយតម្លៃ): សិស្សផ្ទៀងផ្ទាត់ចម្លើយផ្ទាល់ខ្លួន និងកែសម្រួលឱ្យបាន ១០០% ត្រឹមត្រូវ
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 វាស់ស្ទង់ភាពស្ទាត់ជំនាញ និងលំហាត់ពង្រឹងសមត្ថភាពនៅផ្ទះ។"""
        else:
            return f"""
10. INTEGRATION OF PRIMARY TEACHING METHOD («{method_name}»):
   - វិធីសាស្ត្របង្រៀនចម្បងដែលបានជ្រើសរើស៖ «{method_name}» តាមគោលវិធីសិស្សមជ្ឈមណ្ឌល (Student-Centered Approach) ក្នុងទម្រង់ Flipped Classroom (៣% - ៧% - ១០% - ៧៥% - ៥%)៖
   - អនុវត្តយ៉ាងម៉ឺងម៉ាត់នូវគោលការណ៍ TTT 30% / STT 70% និងជំនាញសតវត្សទី២១ (4Cs)៖
     • ជំហានទី ១ (៣%): រដ្ឋបាលថ្នាក់ និងរៀបចំសណ្ដាប់ធ្នាប់។
     • ជំហានទី ២ (៧%): សិស្សជាអ្នកលើកឡើង Muddiest Points ពីផ្ទះ គ្រូដើរតួជាអ្នកសម្របសម្រួល (Facilitator) បំផុសឱ្យសិស្សឆ្លើយបំភ្លឺគ្នាទៅវិញទៅមក។
     • ជំហានទី ៣ (១០%): គ្រូសង្ខេបទ្រឹស្តីស្នូលរហ័ស បំភ្លឺចម្ងល់ និងប្រគល់បេសកកម្មពិភាក្សាស៊ីជម្រៅជាក្រុម{title_str} (ហាមដាក់សំណួរពិភាក្សាវែងក្នុងជំហាននេះ)។
     • ជំហានទី ៤ (៧៥% - CORE ACTIVE LEARNING): សិស្សគ្រប់គ្រងការរៀនដោយខ្លួនឯង (Learner Autonomy)៖
       + ដំណាក់កាល ១ (ពិភាក្សាសំណួរ HOTS & រិះរកដោយស្វ័យភាព): គ្រូដាក់សំណួរពិភាក្សាក្រុម ៣–៤ សំណួរ HOTS, ក្រុមសិស្សពិភាក្សា វិភាគទិន្នន័យ និងស្រង់ខ្លឹមសារដោយសេរីតាមទស្សនៈផ្ទាល់ខ្លួន [ការគិតស៊ីជម្រៅ]
       + ដំណាក់កាល ២ (សហការផលិតស្នាដៃ): ផលិតលទ្ធផលរួមលើ Flipchart A0 ដោយបែងចែកតួនាទីច្បាស់លាស់ [ការសហការ]
       + ដំណាក់កាល ៣ (បទបង្ហាញដឹកនាំដោយសិស្ស): សិស្សដឹកនាំការធ្វើបទបង្ហាញ និងសួរសំណួរដេញដោលគ្នា [ការប្រាស្រ័យទាក់ទង]
       + ដំណាក់កាល ៤ (ការឆ្លុះបញ្ចាំងរួម): ឆ្លុះបញ្ចាំងលើដំណើរការរៀន (Metacognition) និងវាយតម្លៃតាម Rubric
     • ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 ស្ទង់មតិសិស្សលើការយល់ដឹង និងកិច្ចការស្វ័យសិក្សាបន្ត។"""
    else:
        if method_type == "pbl":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំបរិយាកាស និងសណ្ដាប់ធ្នាប់ថ្នាក់រៀន។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): គ្រូចោទសួរសំណួររំលឹកជាស្ពានចម្លងផ្សារភ្ជាប់ទៅកាន់ស្ថានភាពបញ្ហាជាក់ស្តែងនៃមេរៀនថ្មី។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE PBL & HOTS Group Discussion ៧០% STT):
     • គ្រូលើកយក «ស្ថានភាពបញ្ហាជាក់ស្តែង» ពាក់ព័ន្ធនឹង «{lesson_title or 'មេរៀនថ្មី'}» និងពន្យល់ទ្រឹស្តីគន្លឹះសង្ខេប។
     • គ្រូបែងចែកក្រុម ចោទសំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ (≥៧០%) ឱ្យសិស្សវិភាគឫសគល់បញ្ហា និងរៀបចំយុទ្ធសាស្ត្រដោះស្រាយ [ជំនាញដោះស្រាយបញ្ហា និងការគិតស៊ីជម្រៅ] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Reinforcement & Feedback):
     • តំណាងក្រុមបង្ហាញដំណោះស្រាយសង្ខេប ឬអនុវត្តលំហាត់ខ្លី និងវាយតម្លៃតាម Rubric ឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): ដាក់កិច្ចការបញ្ហាជាក់ស្តែងថ្មីសម្រាប់សិស្សដោះស្រាយនៅផ្ទះ និង Exit Ticket 3-2-1។"""
        elif method_type == "pjbl":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំសណ្ដាប់ធ្នាប់ថ្នាក់រៀន។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ផ្សារភ្ជាប់ចំណេះដឹងគ្រឹះទៅកាន់គោលដៅបង្កើតស្នាដៃជាក់ស្តែង។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Project Design & HOTS Group Discussion ៧០% STT):
     • គ្រូណែនាំ Driving Question និងពន្យល់ទ្រឹស្តី/ក្បួនខ្នាតបច្ចេកទេសស្នូលនៃ «{lesson_title or 'មេរៀនថ្មី'}»។
     • ក្រុមសិស្សពិភាក្សាសំណួរ HOTS ៣–៤ សំណួរ (≥៧០%) និងរៀបចំផែនការបង្កើតស្នាដៃគំរូ (Artifact Creation) [ជំនាញ 4Cs] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Brief Showcase & Feedback):
     • ក្រុមនីមួយៗបង្ហាញស្នាដៃសង្ខេប និងទទួល Feedback ស្ថាបនាឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): បន្តអភិវឌ្ឍគម្រោង និងឆ្លុះបញ្ចាំង Exit Ticket 3-2-1។"""
        elif method_type == "ibl":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): ពិនិត្យវត្តមាន និងសណ្ដាប់ធ្នាប់។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ចោទសួរដាស់ការចង់ដឹង បង្កើតជាសំណួរស៊ើបអង្កេតរួម។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Inquiry, HOTS Discussion & Evidence Analysis ៧០% STT):
     • គ្រូផ្ដល់ទិន្នន័យ/តម្រុយ ជំរុញសិស្សបង្កើតសម្មតិកម្មនៃ «{lesson_title or 'មេរៀនថ្មី'}»។
     • ក្រុមសិស្សពិភាក្សាសំណួរ HOTS ៣–៤ សំណួរ (≥៧០%) វិភាគទិន្នន័យ ផ្ទៀងផ្ទាត់សម្មតិកម្ម និងទាញសេចក្តីសន្និដ្ឋានរួម [ការគិតស៊ីជម្រៅ] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Findings Sharing & Check):
     • តំណាងក្រុមបង្ហាញរបកគំហើញសង្ខេប និងឆ្លើយសំណួរផ្ទៀងផ្ទាត់ខ្លីៗសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): ស្វែងរកការអនុវត្តបន្ថែម និង Exit Ticket 3-2-1។"""
        elif method_type == "socratic":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): ពិនិត្យអនាម័យ និងសណ្ដាប់ធ្នាប់។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ចោទសួររំលឹកបែបពិចារណា ផ្សារភ្ជាប់ទៅកាន់មេរៀនថ្មី។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Socratic Dialogue & HOTS Group Discussion ៧០% STT):
     • គ្រូចោទសំណួរដេញដោល HOTS ៣–៤ សំណួរ (≥៧០%) នៃ «{lesson_title or 'មេរៀនថ្មី'}» និងសម្របសម្រួលសិស្សពិភាក្សាក្រុម ដេញដោលទស្សនៈ ការពារគំនិតដោយភស្តុតាង [ការប្រាស្រ័យទាក់ទង & ការគិតស៊ីជម្រៅ]។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Synthesis & Check):
     • សិស្សបកស្រាយស្ថានភាពខ្លី ១ និងសំយោគនិយមន័យគន្លឹះឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): សរសេរឆ្លុះបញ្ចាំងពីទស្សនៈផ្ទាល់ខ្លួន Exit Ticket 3-2-1។"""
        elif method_type == "experimental":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): ពិនិត្យឧបករណ៍ និងសុវត្ថិភាព។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ពិនិត្យចំណេះដឹងទ្រឹស្តី និងច្បាប់សុវត្ថិភាព។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Experimentation & HOTS Analysis ៧០% STT):
     • គ្រូណែនាំឧបករណ៍ និងគោលការណ៍នៃ «{lesson_title or 'មេរៀនថ្មី'}» សិស្សបង្កើតសម្មតិកម្ម ដំណើរការពិសោធន៍ និងពិភាក្សាសំណួរ HOTS ៣–៤ សំណួរ (≥៧០%) វិភាគទិន្នន័យ [ជំនាញអនុវត្ត & 4Cs] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Verification & Mini-Exercise):
     • បូកសរុបក្បួនរួម និងអនុវត្តលំហាត់គណនា/វិភាគខ្លី ១-២ សំណួរឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): បំពេញរបាយការណ៍ពិសោធន៍ និង Exit Ticket 3-2-1។"""
        elif method_type in ("jigsaw", "cooperative"):
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំក្រុមសហការ។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): រំលឹកចំណេះដឹងគ្រឹះដែលជាមូលដ្ឋានសម្រាប់បែងចែកប្រធានបទជំនាញ។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Cooperative / Jigsaw Group Discussion & HOTS ៧០% STT):
     • គ្រូណែនាំខ្លឹមសារស្នូលនៃ «{lesson_title or 'មេរៀនថ្មី'}» បែងចែកក្រុមសហការ (Expert Groups ➔ Home Groups) និងចោទសំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ (≥៧០%)។
     • សិស្សពិភាក្សា បង្រៀនគ្នា និងចងក្រងលទ្ធផលរួមគ្នា [ជំនាញទំនាក់ទំនង និងការសហការ] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Sharing & Consolidation):
     • តំណាងក្រុមបង្ហាញសង្ខេប ឬ Gallery Walk ខ្លីៗ និងផ្ដល់មតិស្ថាបនាឱ្យសមាមាត្រនឹងម៉ោង ១៥% (ហាមញាត់ការពិភាក្សាក្រុមធំចូលជំហានទី ៤!)។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): Exit Ticket 3-2-1 និងកិច្ចការស្រាវជ្រាវពង្រឹងការយល់ដឹង។"""
        elif method_type == "5e":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំបរិយាកាសសិក្សា STEM។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ដំណាក់កាល Engage — គ្រូចោទសួរ ឬបង្ហាញបាតុភូតដើម្បីជំរុញការចង់ដឹង និងផ្សារភ្ជាប់មេរៀនចាស់។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Explore & Explain + HOTS Group Discussion ៧០% STT):
     • Explore: ក្រុមសិស្សរុករក/ពិសោធន៍ និងពិភាក្សាសំណួរ HOTS ៣–៤ សំណួរ (≥៧០%) (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
     • Explain: សិស្សពន្យល់របកគំហើញ រួចគ្រូបំពេញបន្ថែម និងកំណត់និយមន័យ/រូបមន្តផ្លូវការ។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Elaborate):
     • សិស្សអនុវត្តចំណេះដឹងថ្មីដោះស្រាយលំហាត់ ឬស្ថានភាពខ្លី ១-២ ឱ្យសមាមាត្រនឹងម៉ោង ១៥% [ការគិតស៊ីជម្រៅ]។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥% — Evaluate):
     • ដំណាក់កាល Evaluate: ឆ្លុះបញ្ចាំង Exit Ticket 3-2-1 និងដាក់កិច្ចការផ្ទះ។"""
        elif method_type == "direct":
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំសណ្ដាប់ធ្នាប់ថ្នាក់រៀន។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): ពិនិត្យចំណេះដឹងបុរេលក្ខខណ្ឌដែលចាំបាច់សម្រាប់ការរៀនក្បួនថ្មី។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — Explicit Teaching: "I Do" & "We Do" + Guided HOTS Questions):
     • "I Do": គ្រូពន្យល់គោលការណ៍ ច្បាប់ ឬរូបមន្តយ៉ាងក្បោះក្បាយ និងបង្ហាញឧទាហរណ៍គំរូមួយជំហានម្តងៗ។
     • "We Do": គ្រូនាំសិស្សអនុវត្តលំហាត់គំរូ និងចោទសំណួរគន្លឹះ HOTS ៣–៤ សំណួរ (≥៧០%) ពិភាក្សាជាដៃគូ/ក្រុម។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise "You Do" Practice):
     • "You Do": សិស្សអនុវត្តលំហាត់ខ្លី ១-២ ដោយឯករាជ្យ ឬជាដៃគូ គ្រូត្រួតពិនិត្យ និងផ្តល់ Feedback ភ្លាមៗឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): ដាក់លំហាត់អនុវត្តបន្ថែមនៅផ្ទះ និង Exit Ticket 3-2-1។"""
        else:
            return f"""
៤. ការបញ្ជ្រាបវិធីសាស្ត្របង្រៀនចម្បង «{method_name}» ក្នុងកិច្ចតែងការ ៥ ជំហាន (៥% - ១៥% - ៦០% - ១៥% - ៥%)៖
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): រៀបចំសណ្ដាប់ធ្នាប់ថ្នាក់រៀន។
   - ជំហានទី ២ (រំលឹកមេរៀន ១៥%): សិស្សរំលឹក និងសង្ខេបមេរៀនចាស់ គ្រូជាអ្នកសម្របសម្រួល។
   - ជំហានទី ៣ (មេរៀនថ្មី ៦០% — CORE Guided Discovery & HOTS Group Discussion ៧០% STT):
     • គ្រូពន្យល់ទ្រឹស្តីស្នូលសង្ខេប និងចោទសំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ (≥៧០%) ឱ្យសិស្សពិភាក្សា រុករក និងសំយោគគំនិតសំខាន់ៗ [ជំនាញ 4Cs] (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)។
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — Concise Application & Feedback):
     • សិស្សអនុវត្តលំហាត់ពង្រឹងពុទ្ធិខ្លី ឬបង្ហាញសង្ខេប/ផ្ដល់មតិស្ថាបនាឱ្យសមាមាត្រនឹងម៉ោង ១៥%។
   - ជំហានទី ៥ (កិច្ចការផ្ទះ ៥%): Exit Ticket 3-2-1 និងការស្រាវជ្រាវបន្តតាមចំណាប់អារម្មណ៍។"""


# Generate Google NotebookLM 5-Minute Video Micro-Lecture Script
def generate_notebooklm_script_python(subject, grade, lesson_title, main_points):
    p1 = main_points[0] if len(main_points) > 0 else f"គោលការណ៍គ្រឹះ និងនិយមន័យនៃ {lesson_title}"
    p2 = main_points[1] if len(main_points) > 1 else "រូបមន្តគន្លឹះ និងយន្តការដំណើរការ"
    p3 = main_points[2] if len(main_points) > 2 else "ការអនុវត្តជាក់ស្តែង និងឧទាហរណ៍គំរូ"

    return {
        "overviewTitle": f"វីដេអូបង្រៀន ៥ នាទី: «{lesson_title}» ({subject} {grade})",
        "format": "វីដេអូបង្រៀន Micro-Lecture / Explainer Video (៥ នាទី) - ភាសាខ្មែរ",
        "videoDuration": "៥ នាទី",
        "fontSpecification": "Kantumruy Pro (អក្សររត់ និងចំណងជើងក្នុងវីដេអូ)",
        "keyTakeaways": [
            f"ស្វែងយល់ពីនិយមន័យ និងគោលគំនិតចម្បង៖ {p1}",
            f"យន្តការដំណើរការ និងរូបមន្តគន្លឹះ៖ {p2}",
            f"ការផ្សារភ្ជាប់ទ្រឹស្តីទៅនឹងការដោះស្រាយបញ្ហាក្នុងជីវភាពជាក់ស្តែង៖ {p3}"
        ],
        "scriptSegments": [
            {
                "timestamp": "0:00 - 1:00",
                "sceneDescription": "ណែនាំមេរៀន & ចោទបញ្ហាគន្លឹះ",
                "narration": f"សួស្តីប្អូនៗទាំងអស់គ្នា! សូមស្វាគមន៍មកកាន់វីដេអូស្វ័យសិក្សាខ្លី ៥ នាទី នៃមេរៀន «{lesson_title}» ក្នុងមុខវិជ្ជា {subject} {grade}។ ថ្ងៃនេះយើងនឹងស្វែងយល់ពីគោលគំនិតចម្បង និងបញ្ហាគន្លឹះមុនពេលចូលរៀនក្នុងថ្នាក់!",
                "onScreenText": f"មេរៀន៖ {lesson_title} ({subject} {grade})"
            },
            {
                "timestamp": "1:00 - 2:30",
                "sceneDescription": "ពន្យល់ទ្រឹស្តី & រូបមន្តយន្តការស្នូល",
                "narration": f"ចំណុចស្នូលដែលប្អូនៗត្រូវយល់ឱ្យបានស៊ីជម្រៅ គឺ {p1}។ នៅពេលយើងពិនិត្យមើលលម្អិត យន្តការនេះកើតឡើងតាមរយៈ {p2} ដែលជាគន្លឹះមិនអាចខ្វះបានក្នុងការដោះស្រាយលំហាត់ និងកិច្ចការស្រាវជ្រាវ!",
                "onScreenText": f"យន្តការគន្លឹះ៖ {p2}"
            },
            {
                "timestamp": "2:30 - 4:00",
                "sceneDescription": "ឧទាហរណ៍ជាក់ស្តែង & ការផ្សារភ្ជាប់ជីវភាព",
                "narration": f"ឥឡូវនេះសូមក្រឡេកមកមើលការអនុវត្តជាក់ស្តែងក្នុងជីវភាពប្រចាំថ្ងៃ គឺទាក់ទងនឹង {p3}។ ការយល់ដឹងពីចំណុចនេះ នឹងជួយឱ្យប្អូនៗអាចផ្សារភ្ជាប់មេរៀនទៅនឹងសង្គមពិតបានយ៉ាងល្អប្រសើរ!",
                "onScreenText": f"ការអនុវត្តជាក់ស្តែង៖ {p3}"
            },
            {
                "timestamp": "4:00 - 5:00",
                "sceneDescription": "សង្ខេប បេសកកម្ម Muddiest Point & Pre-Test",
                "narration": "ជាចុងក្រោយ សូមប្អូនៗកត់ត្រាចំណុចដែលខ្លួននៅស្រពិចស្រពិល (Muddiest Point) យ៉ាងតិចមួយសំណួរ ព្រមទាំងឆ្លើយវិញ្ញាសា Pre-Test QCM ៥ សំណួរខាងក្រោម ដើម្បីត្រៀមខ្លួនសម្រាប់សកម្មភាពអនុវត្តជាក្រុមក្នុងថ្នាក់!",
                "onScreenText": "កត់ត្រា Muddiest Point & ឆ្លើយវិញ្ញាសា Pre-Test QCM ៥ សំណួរ"
            }
        ],
        "notebooklmPrompt": f"""[SCENE 1: សេចក្តីផ្តើម & បញ្ហាគន្លឹះ] (ពេលវេលា: 00:00 - 00:45)
- អត្ថបទលើស្លាយ: មេរៀន «{lesson_title}» ({subject} {grade}) | គោលបំណង និងបញ្ហាគន្លឹះ
- រូបភាព: បរិយាកាសថ្នាក់រៀនសកម្ម និងរូបភាពផ្សារភ្ជាប់ជីវភាពពិត
- សំឡេងអានបកស្រាយ: សូមស្វាគមន៍គរុនិស្សិត និងប្អូនៗទាំងអស់គ្នា មកកាន់វីដេអូស្វ័យសិក្សាត្រៀមមុនម៉ោងនៃមេរៀន «{lesson_title}» ក្នុងមុខវិជ្ជា {subject} {grade}។

---
[SCENE 2: ទ្រឹស្តីស្នូល & និយមន័យគ្រឹះ] (ពេលវេលា: 00:46 - 01:45)
- អត្ថបទលើស្លាយ: និយមន័យ និងគោលការណ៍គ្រឹះ | {p1}
- រូបភាព: ដ្យាក្រាមគំនូរបំព្រួញនៃទ្រឹស្តីស្នូល
- សំឡេងអានបកស្រាយ: ចំណុចស្នូលដំបូងដែលយើងត្រូវយល់ឱ្យបានស៊ីជម្រៅ គឺ {p1} ដែលជាគ្រឹះមិនអាចខ្វះបាន។

---
[SCENE 3: ការពន្យល់ស៊ីជម្រៅ & យន្តការ] (ពេលវេលា: 01:46 - 03:00)
- អត្ថបទលើស្លាយ: យន្តការដំណើរការ និងរូបមន្តគន្លឹះ | {p2}
- រូបភាព: ដ្យាក្រាមយន្តការ និងដំណាក់កាលលូតលាស់
- សំឡេងអានបកស្រាយ: នៅពេលពិនិត្យមើលឱ្យកាន់តែស៊ីជម្រៅ យន្តការនេះដំណើរការតាមរយៈ {p2}។

---
[SCENE 4: ករណីសិក្សា & ការអនុវត្តជាក់ស្តែង] (ពេលវេលា: 03:01 - 04:15)
- អត្ថបទលើស្លាយ: ការផ្សារភ្ជាប់ទ្រឹស្តីទៅនឹងការដោះស្រាយបញ្ហា | {p3}
- រូបភាព: រូបភាពសកម្មភាពអនុវត្តជាក់ស្តែងក្នុងថ្នាក់រៀន
- សំឡេងអានបកស្រាយ: ឥឡូវនេះសូមក្រឡេកមកមើលការអនុវត្តជាក់ស្តែងក្នុងជីវភាពប្រចាំថ្ងៃ គឺទាក់ទងនឹង {p3}។

---
[SCENE 5: សង្ខេបមេរៀន & ការត្រៀម Pre-Test] (ពេលវេលា: 04:16 - 05:30)
- អត្ថបទលើស្លាយ: សង្ខេបចំណុចគន្លឹះទាំង ៣ | កត់ត្រា Muddiest Point & ឆ្លើយបុរេតេស្ត Pre-Test
- រូបភាព: រូបតំណាងកម្រងសំណួរឌីជីថល Digital Quiz
- សំឡេងអានបកស្រាយ: សូមប្អូនៗកត់ត្រាចំណុចស្រពិចស្រពិល និងឆ្លើយវិញ្ញាសាបុរេតេស្ត Pre-Test QCM មុនចូលរៀនក្នុងថ្នាក់!"""
    }


# Generate Pre-Test QCM with standardized 60%-30%-10% distribution (Diagnostic Readiness)
def generate_pretest_qcm_python(subject, grade, lesson_title, main_points, count=5):
    clean_title = (lesson_title or "មេរៀន").strip()
    subj = (subject or "").lower()
    is_psych_or_info = "ចិត្តវិទ្យា" in subj or "ព័ត៌មាន" in clean_title or "ចងចាំ" in clean_title or "psychology" in subj

    if is_psych_or_info:
        full_list = [
            # 6 EASY QUESTIONS (Q1 - Q6) - 60%
            {
                "number": 1,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "តើអ្វីជា «ការទទួលដឹងតាមរយៈញាណ» (Sensory Register / Sensory Memory) ក្នុងចិត្តវិទ្យាអប់រំ?",
                "options": {
                    "A": "ជាដំណាក់កាលដំបូងនៃការកត់សម្គាល់ព័ត៌មានពីបរិស្ថានតាមរយៈឥន្ទ្រិយារម្មណ៍ទាំង ៥ ក្នុងរយៈពេលខ្លីបំផុត",
                    "B": "ជាការចងចាំចំណេះដឹងអចិន្ត្រៃយ៍ដែលមិនអាចបំភ្លេចបាន",
                    "C": "ជាការគិតពិចារណាដោះស្រាយលំហាត់ស្មុគស្មាញ",
                    "D": "ជាការបដិសេធមិនទទួលយកព័ត៌មានពីខាងក្រៅ"
                },
                "correctAnswer": "A",
                "explanation": "Sensory Register គឺជាច្រកទ្វារដំបូងដែលទទួលរំញោចពីបរិស្ថានតាមរយៈភ្នែក ត្រចៀក ច្រមុះ អណ្តាត និងស្បែក ក្នុងថិរវេលាត្រឹមតែពីរបីវិនាទីប៉ុណ្ណោះ។"
            },
            {
                "number": 2,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "ក្នុងចំណោមឥន្ទ្រិយារម្មណ៍ទាំង៥ តើញាណណាខ្លះដែលដើរតួយ៉ាងសំខាន់បំផុតក្នុងការទទួលព័ត៌មានសម្រាប់ការរៀនសូត្រក្នុងថ្នាក់?",
                "options": {
                    "A": "ចក្ខុវិញ្ញាណ (ការមើលឃើញ) និងសោតវិញ្ញាណ (ការស្តាប់ឮ)",
                    "B": "ឃានវិញ្ញាណ (ការហិតក្លិន) និងជីវ្ហាវិញ្ញាណ (ការភ្លក្សរស)",
                    "C": "កាយវិញ្ញាណតែមួយមុខគត់",
                    "D": "គ្មានឥន្ទ្រិយារម្មណ៍ណាពាក់ព័ន្ធនឹងការរៀនសូត្រឡើយ"
                },
                "correctAnswer": "A",
                "explanation": "ជាង ៨០% នៃព័ត៌មានដែលមនុស្សទទួលបានក្នុងការរៀនសូត្រ គឺឆ្លងកាត់តាមរយៈការមើលឃើញ (Visual) និងការស្តាប់ (Auditory)។"
            },
            {
                "number": 3,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "តើ «ការយកចិត្តទុកដាក់» (Attention) ដើរតួជាអ្វីក្នុងដំណើរការទទួលបានព័ត៌មាន?",
                "options": {
                    "A": "ជាតម្រងជ្រើសរើសព័ត៌មានសំខាន់ពី Sensory Memory បញ្ជូនទៅកាន់ Working Memory",
                    "B": "ជាការបញ្ឈប់ដំណើរការខួរក្បាលមិនឱ្យគិត",
                    "C": "ជាការទន្ទេញចាំមាត់ដោយមិនបាច់យល់",
                    "D": "ជាការបំផ្លាញទិន្នន័យចាស់ៗចោល"
                },
                "correctAnswer": "A",
                "explanation": "ប្រសិនបើគ្មានការយកចិត្តទុកដាក់ (Attention) ទេ ព័ត៌មានដែលប៉ះនឹងញាណនឹងរសាត់បាត់ភ្លាមៗ ដោយមិនអាចឆ្លងចូលទៅក្នុងស្មារតីបានឡើយ។"
            },
            {
                "number": 4,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "យោងតាមទ្រឹស្តីចិត្តវិទ្យារបស់លោក George Miller តើអង្គចងចាំរយៈពេលខ្លី (Short-Term / Working Memory) អាចផ្ទុកព័ត៌មានបានប្រមាណប៉ុន្មានឯកតា (Chunks)?",
                "options": {
                    "A": "៧ ± ២ ឯកតា (ចន្លោះពី ៥ ទៅ ៩ ឯកតា)",
                    "B": "គ្មានដែនកំណត់ អាចផ្ទុករាប់ពាន់ឯកតា",
                    "C": "ត្រឹមតែ ១ ឯកតាតែប៉ុណ្ណោះ",
                    "D": "២០ ទៅ ៣០ ឯកតាក្នុងពេលតែមួយ"
                },
                "correctAnswer": "A",
                "explanation": "ក្បួន Miller's Law (7 ± 2) បញ្ជាក់ថា អង្គចងចាំដំណើរការរបស់មនុស្សមានសមត្ថភាពផ្ទុកព័ត៌មានថ្មីក្នុងកម្រិតកំណត់គឺចន្លោះពី ៥ ទៅ ៩ ឯកតាប៉ុណ្ណោះ។"
            },
            {
                "number": 5,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "តើអ្វីជាតួនាទីចម្បងនៃ «អង្គចងចាំរយៈពេលវែង» (Long-Term Memory)?",
                "options": {
                    "A": "រក្សាទុកចំណេះដឹង ជំនាញ និងបទពិសោធន៍ទុកប្រើប្រាស់ក្នុងរយៈពេលយូរ ឬអចិន្ត្រៃយ៍",
                    "B": "កត់ត្រាព័ត៌មានបណ្ដោះអាសន្នត្រឹមតែ ៥ វិនាទី",
                    "C": "ដំណើរការតែនៅពេលមនុស្សកំពុងដេកលក់ប៉ុណ្ណោះ",
                    "D": "ផ្ទុកតែលេខទូរស័ព្ទដោយមិនផ្ទុកចំណេះដឹងទូទៅ"
                },
                "correctAnswer": "A",
                "explanation": "Long-Term Memory គឺជាឃ្លាំងស្តុកចំណេះដឹងដ៏ធំធេង និងមានថិរវេលារក្សាទុកយូរអង្វែង សម្រាប់ទាញយកមកប្រើប្រាស់នៅពេលត្រូវការ។"
            },
            {
                "number": 6,
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "នៅពេលសិស្សស្តាប់ឮគ្រូពន្យល់ភ្លាមៗ តែភ្លេចបាត់ក្នុងរយៈពេលកន្លះនាទីក្រោយមក តើបាតុភូតនេះកើតឡើងនៅដំណាក់កាលណា?",
                "options": {
                    "A": "នៅដំណាក់កាល Short-Term / Working Memory ដែលមិនទាន់បានឆ្លងកាត់ការ Rehearsal",
                    "B": "នៅដំណាក់កាល Long-Term Memory បាត់បង់ជារៀងរហូត",
                    "C": "ជាជំងឺភ្លេចភ្លាំងធ្ងន់ធ្ងរមិនអាចព្យាបាលបាន",
                    "D": "ជាការចងចាំស្វ័យប្រវត្តិកម្រិតខ្ពស់"
                },
                "correctAnswer": "A",
                "explanation": "ព័ត៌មានក្នុង Working Memory ប្រសិនបើមិនត្រូវបានរំលឹកឡើងវិញ (Rehearsal) ឬកត់ត្រាទុកទេ វានឹងរលាយបាត់ក្នុងរង្វង់ ១៥-៣០ វិនាទី។"
            },
            # 3 MEDIUM QUESTIONS (Q7 - Q9) - 30%
            {
                "number": 7,
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "ក្នុងការបង្រៀនជាក់ស្តែង ដើម្បីជួយកាត់បន្ថយបន្ទុកផ្ទុកនៃ Working Memory របស់សិស្ស តើវិធីសាស្ត្រ «Chunking» (ការបំបែកជាកញ្ចប់តូចៗ) មានអត្ថប្រយោជន៍ដូចម្តេច?",
                "options": {
                    "A": "ជួយចងក្រងទិន្នន័យជាច្រើនឱ្យទៅជាបណ្តុំគំនិតតិចតួច ដែលស្រួលចងចាំ និងងាយយល់",
                    "B": "បង្ខំឱ្យសិស្សទន្ទេញទិន្នន័យទាំងអស់ក្នុងពេលតែមួយ",
                    "C": "កាត់បន្ថយខ្លឹមសារមេរៀនចោលពាក់កណ្តាលដោយមិនបង្រៀន",
                    "D": "មិនមានផលប្រយោជន៍អ្វីទាំងអស់ក្នុងការចងចាំ"
                },
                "correctAnswer": "A",
                "explanation": "Chunking ជួយបំប្លែងព័ត៌មានរាយប៉ាយឱ្យទៅជាក្រុមមានន័យ ធ្វើឱ្យ Working Memory មិនលើសចំណុះ (Cognitive Overload)។"
            },
            {
                "number": 8,
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "យោងតាមទ្រឹស្តី Dual Coding Theory (Paivio) ហេតុអ្វីបានជាការបង្រៀនដែលរួមបញ្ចូលទាំង «ពាក្យសម្តី» និង «រូបភាព» ជួយឱ្យការទទួលបានព័ត៌មានកាន់តែល្អប្រសើរ?",
                "options": {
                    "A": "ព្រោះខួរក្បាលដំណើរការព័ត៌មានតាមរយៈពីរបណ្តាញដាច់ដោយឡែកពីគ្នា (Verbal & Visual) ធ្វើឱ្យដាននៃការចងចាំទ្វេដង",
                    "B": "ព្រោះរូបភាពជួយបង្វែរអារម្មណ៍សិស្សកុំឱ្យស្តាប់គ្រូ",
                    "C": "ព្រោះពាក្យសម្តីមិនអាចបញ្ជូនព័ត៌មានបានឡើយ",
                    "D": "ព្រោះសិស្សចូលចិត្តមើលរូបភាពជាងការគិត"
                },
                "correctAnswer": "A",
                "explanation": "Dual Coding បង្កើតការតភ្ជាប់ទ្វេភាគីក្នុងខួរក្បាល (រូបភាព + សំឡេង) ធ្វើឱ្យដំណើរការកូដទុក (Encoding) កាន់តែស៊ីជម្រៅ។"
            },
            {
                "number": 9,
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "តើការអនុវត្ត «Elaborative Rehearsal» (ការរំលឹកភ្ជាប់ន័យ) ខុសពី «Maintenance Rehearsal» (ការទន្ទេញដដែលៗ) ត្រង់ចំណុចណា?",
                "options": {
                    "A": "Elaborative Rehearsal ភ្ជាប់ចំណេះដឹងថ្មីទៅនឹងចំណេះដឹងចាស់ដែលមានស្រាប់ ចំណែក Maintenance គ្រាន់តែទន្ទេញពាក្យដដែលៗឱ្យចាំបណ្តោះអាសន្ន",
                    "B": "Maintenance Rehearsal បង្កើតការយល់ដឹងស៊ីជម្រៅជាង",
                    "C": "វិធីទាំងពីរដូចគ្នាទាំងស្រុងគ្មានអ្វីប្លែកគ្នាទេ",
                    "D": "Elaborative Rehearsal ប្រើសម្រាប់តែមុខវិជ្ជាភាសាបរទេសប៉ុណ្ណោះ"
                },
                "correctAnswer": "A",
                "explanation": "ការភ្ជាប់ចំណេះដឹងថ្មីទៅកាន់ Schema ចាស់ (Elaborative Rehearsal) គឺជាកត្តាសំខាន់បំផុតដើម្បីបញ្ជូនព័ត៌មានទៅ Long-Term Memory។"
            },
            # 1 HARD QUESTION (Q10) - 10%
            {
                "number": 10,
                "difficulty": "ពិបាក (Hard)",
                "difficultyLevel": "hard",
                "question": "[ស្ថានភាពគរុកោសល្យ] លោកគ្រូសុខកត់សម្គាល់ឃើញថាសិស្សភាគច្រើនមិនអាចធ្វើលំហាត់បានឡើយ បន្ទាប់ពីលោកគ្រូបានពន្យល់ទ្រឹស្តី ៣ ជាប់ៗគ្នារយៈពេល ៤០ នាទីដោយមិនឈប់។ តើបាតុភូតនេះបណ្តាលមកពីអ្វី?",
                "options": {
                    "A": "ការលើសចំណុះនៃការយល់ដឹង (Cognitive Overload) ក្នុង Working Memory ដោយសារព័ត៌មានថ្មីចូលមកច្រើនហួសកំណត់",
                    "B": "សិស្សខ្វះបញ្ញាស្មារតីតាំងពីកំណើត",
                    "C": "បន្ទប់រៀនខ្វះខ្យល់អាកាសបរិសុទ្ធតែមួយមុខ",
                    "D": "ទ្រឹស្តីទាំង ៣ នោះមិនមានតម្លៃក្នុងការរៀនសូត្រ"
                },
                "correctAnswer": "A",
                "explanation": "នៅពេលព័ត៌មានហូរចូល Working Memory ច្រើនហួសកម្រិត (Cognitive Overload) ដោយគ្មានពេលដំណើរការ សិស្សនឹងលែងអាចស្រូបទាញ និងយល់បាន។"
            }
        ]
        if count == 5:
            selected = [full_list[0], full_list[1], full_list[3], full_list[6], full_list[9]]
        elif count <= len(full_list):
            selected = full_list[:count]
        else:
            selected = list(full_list)
            while len(selected) < count:
                base = dict(full_list[len(selected) % len(full_list)])
                base["question"] = f"[អនុវត្តបន្ថែម] {base.get('question', '')}"
                selected.append(base)
        for idx, q in enumerate(selected, 1):
            q["number"] = idx
        return selected

    # Authentic General Subject Bank (No formulaic template phrases)
    p1 = main_points[0] if len(main_points) > 0 else f"គោលគំនិតចម្បង និងនិយមន័យគ្រឹះនៃ {clean_title}"
    p2 = main_points[1] if len(main_points) > 1 else f"លក្ខណៈសម្គាល់ និងគោលការណ៍សំខាន់ៗ"
    p3 = main_points[2] if len(main_points) > 2 else "ការអនុវត្ត និងឧទាហរណ៍ជាក់ស្តែង"
    p4 = main_points[3] if len(main_points) > 3 else "ការដោះស្រាយបញ្ហា និងការវិភាគបែបវិទ្យាសាស្ត្រ"

    gen_list = [
        # 6 Easy
        {
            "number": 1,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"តើគោលគំនិតស្នូល ឬនិយមន័យត្រឹមត្រូវបំផុតនៃ «{clean_title}» ក្នុងមុខវិជ្ជា {subject} សំដៅលើអ្វី?",
            "options": {
                "A": f"ជាគោលការណ៍ ឬដំណើរការដែលកំណត់យ៉ាងច្បាស់អំពី {p1}",
                "B": "ជាបាតុភូតដែលកើតឡើងដោយចៃដន្យគ្មានទំនាក់ទំនងវិទ្យាសាស្ត្រ",
                "C": "ជាការសន្និដ្ឋានដែលមិនមានមូលដ្ឋានច្បាស់លាស់",
                "D": "ជាទ្រឹស្តីដែលលែងប្រើប្រាស់ក្នុងពេលបច្ចុប្បន្ន"
            },
            "correctAnswer": "A",
            "explanation": f"ផ្អែកលើខ្លឹមសារមេរៀនស្នូល និយមន័យ និងគោលការណ៍គ្រឹះនៃ {clean_title} គឺសំដៅលើ {p1}។"
        },
        {
            "number": 2,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"ក្នុងចំណោមចំណុចខាងក្រោម តើមួយណាជាលក្ខណៈសម្គាល់សំខាន់ ឬសមាសភាគស្នូលនៃ «{clean_title}»?",
            "options": {
                "A": f"មានលក្ខណៈស្របតាម {p2}",
                "B": "មិនមានលក្ខណៈសម្គាល់ណាមួយឡើយ",
                "C": "កត្តាខាងក្រៅដែលគ្មានទំនាក់ទំនងជាមួយមេរៀន",
                "D": "ការបដិសេធរាល់ទិន្នន័យជាក់ស្តែង"
            },
            "correctAnswer": "A",
            "explanation": f"លក្ខណៈសម្គាល់ស្នូលនៃ {clean_title} គឺត្រូវអនុលោមតាម {p2}។"
        },
        {
            "number": 3,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"ហេតុអ្វីបានជាការយល់ដឹងអំពី «{clean_title}» មានសារៈសំខាន់ជាមូលដ្ឋានគ្រឹះសម្រាប់ការសិក្សាបន្ត?",
            "options": {
                "A": f"ជួយកសាងចំណេះដឹងគ្រឹះរឹងមាំសម្រាប់ភ្ជាប់ទៅកាន់ {p3}",
                "B": "ការរៀនទន្ទេញដោយមិនបានយល់ពីទំនាក់ទំនងនៃគំនិត",
                "C": "ការផ្តោតតែលើការចងចាំពាក្យគន្លឹះដាច់ដោយឡែក",
                "D": "ការកាត់បន្ថយពេលវេលាសិក្សាដោយមិនគិតវិភាគ"
            },
            "correctAnswer": "A",
            "explanation": f"ចំណេះដឹងគ្រឹះនៃ {clean_title} ជួយឱ្យអ្នកសិក្សាមានទុនគំនិតរឹងមាំក្នុងការឈានទៅអនុវត្ត {p3}។"
        },
        {
            "number": 4,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"តើលំដាប់លំដោយដំបូងបំផុតក្នុងការចាប់ផ្តើមស្វែងយល់អំពី «{clean_title}» ត្រូវផ្អែកលើអ្វី?",
            "options": {
                "A": "ការកំណត់អត្តសញ្ញាណ និងការយល់ច្បាស់ពីពាក្យគន្លឹះគ្រឹះ",
                "B": "ការទាយចម្លើយភ្លាមៗដោយមិនពិនិត្យខ្លឹមសារ",
                "C": "ការរំលងនិយមន័យទៅធ្វើលំហាត់ស្មុគស្មាញភ្លាម",
                "D": "ការផ្តោតតែលើរូបមន្តដោយមិនពិនិត្យលក្ខខណ្ឌគ្រឹះ"
            },
            "correctAnswer": "A",
            "explanation": "ការយល់ច្បាស់លើនិយមន័យ និងពាក្យគន្លឹះគ្រឹះ គឺជាជំហានដំបូងនៃដំណើរការរៀនសូត្រប្រកបដោយប្រសិទ្ធភាព។"
        },
        {
            "number": 5,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"តើកត្តាណាខ្លះដែលជាធាតុផ្សំគាំទ្រឱ្យដំណើរការនៃ «{clean_title}» ប្រព្រឹត្តទៅបានត្រឹមត្រូវ?",
            "options": {
                "A": "លក្ខខណ្ឌប្រតិបត្តិ និងធាតុចូលស្របតាមក្បួនខ្នាតបច្ចេកទេស",
                "B": "កត្តាចៃដន្យដែលមិនអាចគ្រប់គ្រងបាន",
                "C": "ការមិនអើពើចំពោះទិន្នន័យ",
                "D": "ការប្រើប្រាស់ឧបករណ៍ខុសបច្ចេកទេស"
            },
            "correctAnswer": "A",
            "explanation": "ដំណើរការត្រឹមត្រូវទាមទារធាតុចូល និងលក្ខខណ្ឌប្រតិបត្តិស្របតាមស្តង់ដារបច្ចេកទេស។"
        },
        {
            "number": 6,
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"តើច្បាប់ ឬគោលការណ៍គ្រឹះនៃ «{clean_title}» ឆ្លុះបញ្ចាំងពីការពិតបែបណា?",
            "options": {
                "A": "ឆ្លុះបញ្ចាំងពីទំនាក់ទំនងសមហេតុផលដែលត្រូវបានបញ្ជាក់ដោយការពិសោធ ឬការសង្កេត",
                "B": "ឆ្លុះបញ្ចាំងពីការស្មានដោយគ្មានភស្តុតាង",
                "C": "ឆ្លុះបញ្ចាំងពីជំនឿអរូបិយ",
                "D": "ឆ្លុះបញ្ចាំងពីទស្សនៈផ្ទាល់ខ្លួនតែម្នាក់"
            },
            "correctAnswer": "A",
            "explanation": "គោលការណ៍វិទ្យាសាស្ត្រ និងគរុកោសល្យតែងផ្អែកលើទឡ្ហីករណ៍ និងការផ្ទៀងផ្ទាត់ជាក់ស្តែង។"
        },
        # 3 Medium
        {
            "number": 7,
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"នៅពេលអនុវត្តគោលការណ៍នៃ «{clean_title}» ទៅក្នុងស្ថានភាពជាក់ស្តែង តើត្រូវប្រកាន់ខ្ជាប់ជំហានបែបណា?",
            "options": {
                "A": f"វិភាគទិន្នន័យជាក់ស្តែង -> ជ្រើសរើសវិធីសាស្ត្រស្រប ({p3}) -> ផ្ទៀងផ្ទាត់លទ្ធផលតាមស្តង់ដារ",
                "B": "អនុវត្តតាមតែអារម្មណ៍ដោយគ្មានផែនការ",
                "C": "ផ្លាស់ប្តូរគោលការណ៍ឱ្យស្របតាមការចង់បាន",
                "D": "រំលងការត្រួតពិនិត្យសុពលភាព"
            },
            "correctAnswer": "A",
            "explanation": f"ការអនុវត្តត្រឹមត្រូវតម្រូវឱ្យវិភាគទិន្នន័យ ប្រើវិធីសាស្ត្រស្របតាម {p3} និងផ្ទៀងផ្ទាត់លទ្ធផល។"
        },
        {
            "number": 8,
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"តើឧទាហរណ៍ជាក់ស្តែងមួយណាដែលបង្ហាញពីទំនាក់ទំនងរវាង «{clean_title}» និងជីវភាពរស់នៅប្រចាំថ្ងៃ?",
            "options": {
                "A": f"ការយកគោលការណ៍ {p3} ទៅបង្កើនប្រសិទ្ធភាពការងារ និងការសម្រេចចិត្តប្រចាំថ្ងៃ",
                "B": "ការអនុវត្តដែលផ្ទុយនឹងច្បាប់ធម្មជាតិ",
                "C": "ការបង្កឱ្យមានការខូចខាតធនធាន",
                "D": "មិនមានទំនាក់ទំនងជាមួយជីវភាពជាក់ស្តែងឡើយ"
            },
            "correctAnswer": "A",
            "explanation": f"ចំណេះដឹងនៃ {clean_title} ជួយដោះស្រាយបញ្ហា និងបង្កើនប្រសិទ្ធភាពជាក់ស្តែងស្របតាម {p3}។"
        },
        {
            "number": 9,
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"នៅពេលប្រៀបធៀបករណីពីរផ្សេងគ្នានៃ «{clean_title}» តើកត្តាស្នូលណាដែលកំណត់ភាពជោគជ័យ?",
            "options": {
                "A": "ភាពសុក្រឹតនៃការគ្រប់គ្រងអថេរ និងការអនុវត្តតាមលក្ខខណ្ឌបច្ចេកទេស",
                "B": "ការទស្សន៍ទាយលទ្ធផលមុនពេលចាប់ផ្តើម",
                "C": "ការលុបបំបាត់ភស្តុតាងដែលមិនត្រូវនឹងការគិត",
                "D": "កត្តាសំណាងសុទ្ធសាធ"
            },
            "correctAnswer": "A",
            "explanation": "ភាពជោគជ័យពឹងផ្អែកលើការគ្រប់គ្រងអថេរ និងភាពម៉ត់ចត់នៃការអនុវត្តបច្ចេកទេស។"
        },
        # 1 Hard
        {
            "number": 10,
            "difficulty": "ពិបាក (Hard)",
            "difficultyLevel": "hard",
            "question": f"[ការវិភាគ និងដោះស្រាយបញ្ហា] ឧបមាថាមានភាពមិនប្រក្រតី ឬឧបសគ្គស្មុគស្មាញកើតឡើងក្នុង «{clean_title}»។ តើអ្នកគួរវិភាគរកឫសគល់បញ្ហាយ៉ាងដូចម្តេច?",
            "options": {
                "A": f"កំណត់អថេរមិនប្រក្រតី -> ផ្ទៀងផ្ទាត់ជាមួយគោលការណ៍ {p1} & {p4} -> កែសម្រួលកត្តាគន្លឹះដើម្បីស្តារលំនឹង",
                "B": "បោះបង់ការងារចោល និងសន្និដ្ឋានថាប្រព័ន្ធបរាជ័យទាំងស្រុង",
                "C": "ផ្លាស់ប្តូរទិន្នន័យដើម្បីឱ្យត្រូវនឹងទ្រឹស្តី",
                "D": "មិនអើពើចំពោះបញ្ហានោះឡើយ"
            },
            "correctAnswer": "A",
            "explanation": f"ការដោះស្រាយបញ្ហាស្មុគស្មាញតម្រូវឱ្យវិភាគរកឫសគល់បញ្ហា និងផ្ទៀងផ្ទាត់ជាមួយគោលការណ៍ {p4}។"
        }
    ]

    if count == 5:
        selected = [gen_list[0], gen_list[1], gen_list[2], gen_list[6], gen_list[9]]
    elif count <= len(gen_list):
        selected = gen_list[:count]
    else:
        selected = list(gen_list)
        while len(selected) < count:
            base = dict(gen_list[len(selected) % len(gen_list)])
            base["question"] = f"[អនុវត្តបន្ថែម] {base.get('question', '')}"
            selected.append(base)
    for idx, q in enumerate(selected, 1):
        q["number"] = idx
    return selected


# Generate Post-Test MCQ with standardized 20%-60%-20% distribution (Mastery Assessment)
def generate_posttest_mcq_python(subject, grade, lesson_title, main_points=None, count=5):
    if not main_points:
        main_points = []
    
    clean_title = (lesson_title or "មេរៀន").strip()
    subj = (subject or "").lower()
    is_psych_or_info = "ចិត្តវិទ្យា" in subj or "ព័ត៌មាន" in clean_title or "ចងចាំ" in clean_title or "psychology" in subj

    if is_psych_or_info:
        full_post = [
            # 2 EASY QUESTIONS (Q1, Q2) - 20%
            {
                "number": 1,
                "bloom": "Remember & Understand",
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "តើយន្តការនៃការទទួលបាន និងដំណើរការព័ត៌មាន (Information Processing Model) ចែកចេញជាប៉ុន្មានដំណាក់កាលស្នូល?",
                "options": {
                    "A": "៣ ដំណាក់កាលស្នូល៖ Sensory Register -> Working Memory -> Long-Term Memory",
                    "B": "ត្រឹមតែ ១ ដំណាក់កាលគត់ គឺការទន្ទេញចាំមាត់",
                    "C": "២ ដំណាក់កាល គឺការស្តាប់ឮ និងការភ្លេច",
                    "D": "៥ ដំណាក់កាលដោយគ្មានទំនាក់ទំនងគ្នា"
                },
                "correctAnswer": "A",
                "explanation": "គំរូ Atkinson-Shiffrin បញ្ជាក់យ៉ាងច្បាស់ពីដំណាក់កាលទាំងបីនៃការដំណើរការព័ត៌មានក្នុងចិត្តវិទ្យាយល់ដឹង។"
            },
            {
                "number": 2,
                "bloom": "Remember & Understand",
                "difficulty": "ងាយ (Easy)",
                "difficultyLevel": "easy",
                "question": "តើអ្វីជា «គ្រោងចំណេះដឹង» (Schema) ក្នុងអង្គចងចាំរយៈពេលវែង?",
                "options": {
                    "A": "ជាបណ្តាញរៀបចំចំណេះដឹង និងគំនិតដែលទាក់ទងគ្នា ដែលជួយឱ្យមនុស្សយល់ពីពិភពជុំវិញខ្លួន",
                    "B": "ជាការចងចាំពាក្យមួយម៉ាត់ដាច់ដោយឡែក",
                    "C": "ជាកោសិកាខួរក្បាលដែលមិនដំណើរការ",
                    "D": "ជាអារម្មណ៍ភ័យខ្លាចពេលជួបបញ្ហា"
                },
                "correctAnswer": "A",
                "explanation": "Schema គឺជាគ្រោងគំនិត ឬប្រព័ន្ធរៀបចំព័ត៌មានក្នុងខួរក្បាល ដែលជួយឱ្យយើងបកស្រាយ និងបញ្ចូលព័ត៌មានថ្មីៗបានយ៉ាងឆាប់រហ័ស។"
            },
            # 6 MEDIUM QUESTIONS (Q3 - Q8) - 60%
            {
                "number": 3,
                "bloom": "Apply",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "ក្នុងការបង្រៀនជាក់ស្តែង ដើម្បីទាក់ទាញ «ការយកចិត្តទុកដាក់ជ្រើសរើស» (Selective Attention) របស់សិស្ស តើគ្រូគួរអនុវត្តវិធីណាដែលល្អបំផុត?",
                "options": {
                    "A": "ប្រើប្រាស់សំណួរចោទសួរដាស់គំនិត សម្ភារឧបទេសរូបភាពច្បាស់ និងការផ្លាស់ប្តូរកាយវិការបង្រៀន",
                    "B": "និយាយសំឡេងដដែលៗស្មើៗគ្នាតាំងពីដើមដល់ចប់ម៉ោង",
                    "C": "ដាក់ស្លាយដែលមានតែអក្សរតូចៗណែនពេញអេក្រង់",
                    "D": "ហាមសិស្សមិនឱ្យសួរនាំ ឬធ្វើសកម្មភាពអ្វីទាំងអស់"
                },
                "correctAnswer": "A",
                "explanation": "ការប្រែប្រួលរំញោច (Stimulus variation) និងការចោទសួរជួយទាញ Attention ពី Sensory Memory ចូលទៅ Working Memory បានយ៉ាងមានប្រសិទ្ធភាព។"
            },
            {
                "number": 4,
                "bloom": "Apply",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "នៅពេលសិស្សកំពុងគិតដោះស្រាយលំហាត់ ឬវិភាគអត្ថបទ តើអង្គចងចាំណាដែលកំពុងបំពេញការងារសកម្មបំផុត?",
                "options": {
                    "A": "Working Memory (អង្គចងចាំដំណើរការ / អង្គចងចាំរយៈពេលខ្លី)",
                    "B": "Sensory Register តែមួយមុខ",
                    "C": "មិនមានអង្គចងចាំណាដំណើរការឡើយ",
                    "D": "កាយវិញ្ញាណនៃការប៉ះពាល់"
                },
                "correctAnswer": "A",
                "explanation": "Working Memory គឺជាកន្លែងធ្វើការសកម្មនៃខួរក្បាល (Mental Workspace) សម្រាប់រក្សាទុក និងចាត់ចែងព័ត៌មានក្នុងពេលដំណាលគ្នា។"
            },
            {
                "number": 5,
                "bloom": "Analyze",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "យោងតាមទ្រឹស្តីបន្ទុកនៃការយល់ដឹង (Cognitive Load Theory) តើគ្រូអាចកាត់បន្ថយ Extraneous Cognitive Load (បន្ទុកឥតប្រយោជន៍) យ៉ាងដូចម្តេច?",
                "options": {
                    "A": "លុបបំបាត់ព័ត៌មានរំខានដែលមិនទាក់ទងនឹងមេរៀន និងបង្ហាញខ្លឹមសារតាមលំដាប់លំដោយសាមញ្ញទៅស្មុគស្មាញ",
                    "B": "ចាក់ភ្លេងឮខ្លាំងៗក្នុងពេលពន្យល់មេរៀនស្មុគស្មាញ",
                    "C": "ដាក់លំហាត់ពិបាកបំផុតតាំងពីដើមម៉ោងរៀន",
                    "D": "ឱ្យសិស្សមើលអត្ថបទវែងអន្លាយដោយគ្មានការណែនាំ"
                },
                "correctAnswer": "A",
                "explanation": "ការរៀបចំមេរៀនច្បាស់លាស់ មិនមានកត្តារំខាន ជួយការពារកុំឱ្យ Working Memory ត្រូវចំណាយថាមពលលើរឿងឥតប្រយោជន៍។"
            },
            {
                "number": 6,
                "bloom": "Apply & Solve",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "ហេតុអ្វីបានជាបច្ចេកទេស «ការអនុវត្តរំលឹកឡើងវិញ» (Retrieval Practice ដូចជាការធ្វើតេស្តសាកល្បង) មានប្រសិទ្ធភាពជាងការគ្រាន់តែអានសៀវភៅឡើងវិញ?",
                "options": {
                    "A": "ជួយពង្រឹងផ្លូវប្រសាទ (Neural Pathways) ក្នុងការទាញយកព័ត៌មានពី Long-Term Memory និងធ្វើឱ្យការចងចាំរឹងមាំ",
                    "B": "ជួយឱ្យសិស្សចំណាយពេលតិចជាងមុនដោយមិនបាច់គិត",
                    "C": "ធ្វើឱ្យសិស្សអាចទន្ទេញដោយមិនបាច់យល់",
                    "D": "មិនមានភាពខុសគ្នារវាងវិធីទាំងពីរឡើយ"
                },
                "correctAnswer": "A",
                "explanation": "Retrieval Practice បង្កើត Testing Effect ដែលទាមទារឱ្យខួរក្បាលប្រឹងប្រែងទាញព័ត៌មានមកប្រើ ធ្វើឱ្យដាននៃការចងចាំរឹងមាំយូរអង្វែង។"
            },
            {
                "number": 7,
                "bloom": "Analyze",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "ក្នុងចំណោមវិធីសាស្ត្រខាងក្រោម តើវិធីណាដែលជួយដល់ដំណើរការ Encoding ក្នុងកម្រិតស៊ីជម្រៅ (Deep Processing)?",
                "options": {
                    "A": "ការលើកឧទាហរណ៍ជាក់ស្តែង និងការបកស្រាយខ្លឹមសារដោយពាក្យផ្ទាល់ខ្លួនរបស់សិស្ស",
                    "B": "ការអានឮៗតាមគ្រូដោយមិនគិត",
                    "C": "ការចម្លងអត្ថបទពីក្តារខៀនទាំងស្រុង",
                    "D": "ការសម្លឹងមើលសៀវភៅដោយមិនកត់ត្រា"
                },
                "correctAnswer": "A",
                "explanation": "Deep Processing ទាមទារឱ្យមានការវិភាគន័យ (Semantic Analysis) និងការផ្សារភ្ជាប់គំនិតផ្ទាល់ខ្លួន ធ្វើឱ្យការចងចាំស្ថិតស្ថេរ។"
            },
            {
                "number": 8,
                "bloom": "Analyze",
                "difficulty": "មធ្យម (Medium)",
                "difficultyLevel": "medium",
                "question": "នៅពេលសិស្សច្រឡំមេរៀនថ្មីជាមួយមេរៀនចាស់ (Interference) តើគ្រូគួរជួយសិស្សដោយវិធីណា?",
                "options": {
                    "A": "ធ្វើតារាងប្រៀបធៀបបង្ហាញចំណុចដូចគ្នា និងចំណុចខុសគ្នាឱ្យបានច្បាស់លាស់",
                    "B": "ស្តីបន្ទោសសិស្សដែលមិនយកចិត្តទុកដាក់",
                    "C": "ឈប់បង្រៀនមេរៀនចាស់ចោលទាំងស្រុង",
                    "D": "បណ្តោយឱ្យសិស្សយល់ច្រឡំបន្តទៀត"
                },
                "correctAnswer": "A",
                "explanation": "ការធ្វើតារាងប្រៀបធៀប (Comparative Chart) ជួយបង្កើតព្រំដែនច្បាស់លាស់រវាង Schemas ទាំងពីរ បំបាត់ការជ្រៀតជ្រែក (Interference)។"
            },
            # 2 HARD QUESTIONS (Q9, Q10) - 20%
            {
                "number": 9,
                "bloom": "Evaluate & Create",
                "difficulty": "ពិបាក (Hard)",
                "difficultyLevel": "hard",
                "question": "[ការវាយតម្លៃគរុកោសល្យ] សិស្សម្នាក់អាចទន្ទេញនិយមន័យបានយ៉ាងល្អ ប៉ុន្តែនៅពេលគ្រូឱ្យសរសេរវិភាគលើបញ្ហាជាក់ស្តែង សិស្សនោះមិនអាចធ្វើបានឡើយ។ យោងតាមទ្រឹស្តី Information Processing តើដំណើរការខួរក្បាលរបស់សិស្សនេះខ្វះចន្លោះនៅត្រង់ណា?",
                "options": {
                    "A": "ខ្វះការផ្សារភ្ជាប់ Schema ស៊ីជម្រៅក្នុង Long-Term Memory (ព័ត៌មានត្រូវបានកូដទុកត្រឹមតែ Surface Level ដោយគ្មាន Semantic Encoding)",
                    "B": "Sensory Register មិនដំណើរការ",
                    "C": "ខួរក្បាលមិនមាន Long-Term Memory",
                    "D": "សិស្សមានការចងចាំល្អឥតខ្ចោះគ្រប់វិមាត្រ"
                },
                "correctAnswer": "A",
                "explanation": "ការចងចាំចាំមាត់ (Rote memorization) ផ្ទុកព័ត៌មានត្រឹមតែស្រទាប់លើ មិនបានកសាងបណ្តាញតភ្ជាប់ Schema ក្នុងកម្រិត semantic ឡើយ ទើបមិនអាចទាញយកមកវិភាគបាន។"
            },
            {
                "number": 10,
                "bloom": "Evaluate & Create",
                "difficulty": "ពិបាក (Hard)",
                "difficultyLevel": "hard",
                "question": "[ការរចនាការបង្រៀនកម្រិតខ្ពស់] ដើម្បីរៀបចំកិច្ចតែងការបង្រៀនដែលគាំទ្រទាំងស្រុងដល់យន្តការទទួលបានព័ត៌មាន តើគ្រូគួរបញ្ចូលលំដាប់លំដោយសកម្មភាពយ៉ាងដូចម្តេច?",
                "options": {
                    "A": "ទាក់ទាញ Attention (សំណួរគន្លឹះ) -> បង្ហាញព័ត៌មានជា Chunks -> ផ្តល់សកម្មភាព Elaborative Practice -> វាស់ស្ទង់ដោយ Retrieval Practice",
                    "B": "ឱ្យសិស្សអានស្ងាត់ៗ ៤៥ នាទី -> ដាក់ពិន្ទុភ្លាមៗ",
                    "C": "គ្រូនិយាយម្នាក់ឯងតាំងពីដើមដល់ចប់ដោយគ្មានសកម្មភាពសិស្ស",
                    "D": "ឱ្យសិស្សធ្វើលំហាត់ពិបាកមុនពេលពន្យល់ទ្រឹស្តី"
                },
                "correctAnswer": "A",
                "explanation": "លំដាប់នេះស្របតាមគំរូ Gagné's 9 Events of Instruction និងទ្រឹស្តី Information Processing ទាំងស្រុង ដែលធានាប្រសិទ្ធភាពរៀនសូត្រខ្ពស់បំផុត។"
            }
        ]
        if count == 5:
            selected = [full_post[0], full_post[2], full_post[3], full_post[5], full_post[8]]
        elif count <= len(full_post):
            selected = full_post[:count]
        else:
            selected = list(full_post)
            while len(selected) < count:
                base = dict(full_post[len(selected) % len(full_post)])
                base["question"] = f"[អនុវត្តបន្ថែម] {base.get('question', '')}"
                selected.append(base)
        for idx, q in enumerate(selected, 1):
            q["number"] = idx
        return selected

    # Authentic General Subject Bank (Mastery Bloom 20%-60%-20%)
    p1 = main_points[0] if len(main_points) > 0 else f"ទ្រឹស្តី និងគោលការណ៍គ្រឹះនៃ {clean_title}"
    p2 = main_points[1] if len(main_points) > 1 else f"វិធីសាស្ត្រគន្លឹះ និងការអនុវត្ត {subject}"
    p3 = main_points[2] if len(main_points) > 2 else "ការដោះស្រាយបញ្ហាក្នុងជីវភាពជាក់ស្តែង"
    p4 = main_points[3] if len(main_points) > 3 else "ការវិភាគ និងការវាយតម្លៃកម្រិតខ្ពស់"

    gen_post = [
        # 2 Easy
        {
            "number": 1,
            "bloom": "Remember & Understand",
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"តើគោលការណ៍ស្នូលដែលបញ្ជាក់អំពីខ្លឹមសារនៃ «{clean_title}» ក្នុងមុខវិជ្ជា {subject} ចែងអំពីអ្វីចម្បង?",
            "options": {
                "A": f"ជាគោលការណ៍គ្រឹះដែលកំណត់អំពី {p1}",
                "B": "ជាបាតុភូតដែលកើតឡើងដោយចៃដន្យគ្មានច្បាប់ទម្លាប់",
                "C": "ជាទ្រឹស្តីដែលមិនអាចយកមកអនុវត្តជាក់ស្តែងបានឡើយ",
                "D": "ជាការសន្មតដែលគ្មានមូលដ្ឋានវិទ្យាសាស្ត្រ"
            },
            "correctAnswer": "A",
            "explanation": f"គោលការណ៍គ្រឹះនៃ {clean_title} គឺកំណត់យ៉ាងច្បាស់អំពី {p1}។"
        },
        {
            "number": 2,
            "bloom": "Remember & Understand",
            "difficulty": "ងាយ (Easy)",
            "difficultyLevel": "easy",
            "question": f"ក្នុងចំណោមសមាសភាគខាងក្រោម តើមួយណាជាមូលដ្ឋានមិនអាចខ្វះបានសម្រាប់ទ្រទ្រង់ «{clean_title}»?",
            "options": {
                "A": f"សមាសភាគស្របតាម {p2}",
                "B": "កត្តាចៃដន្យគ្មានទិសដៅ",
                "C": "ការបោះបង់គោលការណ៍បច្ចេកទេស",
                "D": "ការមិនអើពើចំពោះលក្ខខណ្ឌប្រតិបត្តិ"
            },
            "correctAnswer": "A",
            "explanation": f"សមាសភាគគ្រឹះនៃ {clean_title} តម្រូវឱ្យមានការអនុវត្តស្របតាម {p2}។"
        },
        # 6 Medium
        {
            "number": 3,
            "bloom": "Apply",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"នៅពេលអនុវត្តគោលការណ៍នៃ «{clean_title}» ទៅដោះស្រាយស្ថានភាពជាក់ស្តែង តើត្រូវចាប់ផ្តើមពីចំណុចណា?",
            "options": {
                "A": f"កំណត់បម្រាប់ និងលក្ខខណ្ឌជាក់ស្តែង -> ប្រើប្រាស់វិធីសាស្ត្រ {p2} -> វាយតម្លៃ និងផ្ទៀងផ្ទាត់លទ្ធផល",
                "B": "ទាយចម្លើយភ្លាមៗដោយមិនបាច់ពិនិត្យបម្រាប់",
                "C": "ប្រើវិធីសាស្ត្រណាក៏បានដោយមិនបាច់ផ្ទៀងផ្ទាត់លក្ខខណ្ឌ",
                "D": "សរសេរតែចម្លើយចុងក្រោយដោយគ្មានដំណោះស្រាយ"
            },
            "correctAnswer": "A",
            "explanation": "ការអនុវត្តត្រឹមត្រូវតម្រូវឱ្យវិភាគបម្រាប់ ប្រើវិធីសាស្ត្រស្រប និងផ្ទៀងផ្ទាត់លទ្ធផល។"
        },
        {
            "number": 4,
            "bloom": "Apply & Solve",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"តើឧទាហរណ៍ជាក់ស្តែងមួយណាដែលឆ្លុះបញ្ចាំងពីការយក «{clean_title}» ទៅប្រើប្រាស់ក្នុងជីវភាព ឬការងារប្រកបដោយប្រសិទ្ធភាព?",
            "options": {
                "A": f"ការអនុវត្តជាក់ស្តែងស្របតាម {p3} ដើម្បីបង្កើនប្រសិទ្ធភាព និងភាពច្បាស់លាស់",
                "B": "ការប្រើប្រាស់ដែលផ្ទុយនឹងគោលការណ៍បច្ចេកទេស",
                "C": "ការបោះបង់វិធីសាស្ត្រវិទ្យាសាស្ត្រចោលទាំងស្រុង",
                "D": "ការអនុវត្តដែលបង្កឱ្យមានការខាតបង់ធនធាន"
            },
            "correctAnswer": "A",
            "explanation": f"ការអនុវត្តជាក់ស្តែងនៃ {clean_title} ជួយដោះស្រាយបញ្ហា និងបង្កើនប្រសិទ្ធភាពស្របតាម {p3}។"
        },
        {
            "number": 5,
            "bloom": "Analyze",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"នៅពេលធ្វើការវិភាគប្រៀបធៀបករណីសិក្សានៃ «{clean_title}» តើកត្តាស្នូលណាដែលកំណត់ភាពខុសគ្នានៃលទ្ធផល?",
            "options": {
                "A": f"ទំនាក់ទំនងរវាងអថេរ និងលក្ខខណ្ឌប្រតិបត្តិការស្របតាម {p4}",
                "B": "ការកើនឡើងនៃកត្តាចៃដន្យដែលមិនអាចគ្រប់គ្រងបាន",
                "C": "ការមិនអើពើចំពោះបម្រែបម្រួលបរិស្ថានជុំវិញ",
                "D": "ការសន្និដ្ឋានដោយផ្អែកលើការស្មានសុទ្ធសាធ"
            },
            "correctAnswer": "A",
            "explanation": "ការវិភាគបែបស៊ីជម្រៅតម្រូវឱ្យពិនិត្យទំនាក់ទំនងរវាងអថេរ និងលក្ខខណ្ឌជាក់ស្តែង។"
        },
        {
            "number": 6,
            "bloom": "Apply & Solve",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"ប្រសិនបើតម្រូវឱ្យជ្រើសរើសដំណោះស្រាយល្អបំផុតសម្រាប់ «{clean_title}» ក្នុងលក្ខខណ្ឌកំណត់ តើគួរផ្អែកលើលក្ខណៈវិនិច្ឆ័យណា?",
            "options": {
                "A": "ភាពជាក់ស្តែង សន្សំសំចៃធនធាន និងស្របតាមគោលការណ៍បច្ចេកទេស",
                "B": "ជ្រើសរើសវិធីសាស្ត្រដែលងាយស្រួលបំផុតដោយមិនគិតពីលទ្ធផល",
                "C": "ពឹងផ្អែកលើការសម្រេចចិត្តដោយចៃដន្យ",
                "D": "ជ្រើសរើសវិធីដែលចំណាយពេលវេលាច្រើនបំផុត"
            },
            "correctAnswer": "A",
            "explanation": "ការសម្រេចចិត្តប្រកបដោយវិជ្ជាជីវៈត្រូវគិតគូរពីប្រសិទ្ធភាព សុពលភាព និងការសន្សំសំចៃធនធាន។"
        },
        {
            "number": 7,
            "bloom": "Analyze",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"តើការយល់ដឹងអំពីចំណុចខ្សោយ ឬដែនកំណត់នៃ «{clean_title}» ជួយអ្នកសិក្សាដូចម្តេច?",
            "options": {
                "A": "ជួយការពារកំហុសឆ្គង និងរៀបចំវិធានការបង្ការជាមុន",
                "B": "ធ្វើឱ្យបាត់បង់ទំនុកចិត្តលើខ្លឹមសារមេរៀន",
                "C": "មិនមានប្រយោជន៍អ្វីទាំងអស់",
                "D": "នាំឱ្យមានការយល់ច្រឡំបន្ថែម"
            },
            "correctAnswer": "A",
            "explanation": "ការយល់ដឹងពីដែនកំណត់ជួយពង្រឹងការត្រិះរិះពិចារណា និងបង្ការហានិភ័យក្នុងការអនុវត្ត។"
        },
        {
            "number": 8,
            "bloom": "Analyze",
            "difficulty": "មធ្យម (Medium)",
            "difficultyLevel": "medium",
            "question": f"នៅពេលទិន្នន័យជាក់ស្តែងបង្ហាញភាពខុសគ្នាបន្តិចបន្តួចពីទ្រឹស្តីនៃ «{clean_title}» តើគួរវាយតម្លៃបែបណា?",
            "options": {
                "A": "ពិនិត្យឡើងវិញនូវលក្ខខណ្ឌពិសោធ ឬកត្តាអន្តរាគមន៍ខាងក្រៅដែលជះឥទ្ធិពល",
                "B": "បដិសេធទិន្នន័យជាក់ស្តែងចោលភ្លាមៗ",
                "C": "សន្និដ្ឋានថាទ្រឹស្តីខុសទាំងស្រុងដោយគ្មានការស្រាវជ្រាវបន្ថែម",
                "D": "មិនអើពើចំពោះភាពលម្អៀងនោះ"
            },
            "correctAnswer": "A",
            "explanation": "ការវាយតម្លៃវិទ្យាសាស្ត្រតម្រូវឱ្យវិភាគរកកត្តាអន្តរាគមន៍ ឬលក្ខខណ្ឌដែលបណ្តាលឱ្យមានភាពលម្អៀង។"
        },
        # 2 Hard
        {
            "number": 9,
            "bloom": "Evaluate & Create",
            "difficulty": "ពិបាក (Hard)",
            "difficultyLevel": "hard",
            "question": f"[ការវាយតម្លៃ និងការដោះស្រាយបញ្ហា] ប្រសិនបើជួបប្រទះស្ថានភាពស្មុគស្មាញ ឬភាពយល់ច្រឡំ (Misconception) លើ «{clean_title}» តើគួរវាយតម្លៃ និងកែលម្អយ៉ាងដូចម្តេច?",
            "options": {
                "A": f"បង្កើតស្ថានភាព Cognitive Conflict -> ផ្ទៀងផ្ទាត់លើទឡ្ហីករណ៍ជាក់ស្តែង -> កែសម្រួល Schema ឱ្យត្រូវតាម {p1}",
                "B": "បដិសេធរាល់ការកែលម្អ និងរក្សាការយល់ខុសដដែល",
                "C": "ស្តីបន្ទោសអ្នករៀនដោយមិនផ្តល់ការពន្យល់",
                "D": "រំលងបញ្ហានោះចោលដោយមិនដោះស្រាយ"
            },
            "correctAnswer": "A",
            "explanation": "ការវាយតម្លៃកម្រិតខ្ពស់តម្រូវឱ្យវិភាគរកឫសគល់នៃកំហុស និងបង្កើតដំណោះស្រាយកែតម្រូវ Schema ឱ្យត្រឹមត្រូវ។"
        },
        {
            "number": 10,
            "bloom": "Evaluate & Create",
            "difficulty": "ពិបាក (Hard)",
            "difficultyLevel": "hard",
            "question": f"[ការសំយោគ និងការច្នៃប្រឌិត] តើគំរូដំណោះស្រាយ ឬការរចនាបែបណាដែលឆ្លុះបញ្ចាំងពីការយល់ដឹងកម្រិតខ្ពស់បំផុតនៃ «{clean_title}»?",
            "options": {
                "A": f"ការរួមបញ្ចូលគោលការណ៍ {p1} ជាមួយបច្ចេកវិទ្យាទំនើប ដើម្បីបង្កើតដំណោះស្រាយថ្មីប្រកបដោយនវានុវត្តន៍",
                "B": "ការចម្លងលំនាំចាស់ទាំងស្រុងដោយគ្មានការកែច្នៃ",
                "C": "ការអនុវត្តដែលមិនគិតពីនិរន្តរភាព",
                "D": "ការបដិសេធមិនទទួលយកគំនិតច្នៃប្រឌិត"
            },
            "correctAnswer": "A",
            "explanation": "ការសំយោគកម្រិត Bloom កំពូលទាមទារការរួមបញ្ចូលចំណេះដឹងពហុវិស័យដើម្បីបង្កើតនវានុវត្តន៍ថ្មី។"
        }
    ]

    if count == 5:
        selected = [gen_post[0], gen_post[2], gen_post[3], gen_post[5], gen_post[8]]
    elif count <= len(gen_post):
        selected = gen_post[:count]
    else:
        selected = list(gen_post)
        while len(selected) < count:
            base = dict(gen_post[len(selected) % len(gen_post)])
            base["question"] = f"[អនុវត្តបន្ថែម] {base.get('question', '')}"
            selected.append(base)
    for idx, q in enumerate(selected, 1):
        q["number"] = idx
    return selected

def generate_active_rubric_python(lesson_title, subject):
    return [
        {
            "criterion": "១. ការសហការ និងការចូលរួមក្នុងក្រុម (Collaboration & Engagement)",
            "levels": [
                "កម្រិត ១ (ត្រូវការកែលម្អ): អសកម្ម មិនសូវចូលរួមបញ្ចេញមតិ ឬធ្វើការតែម្នាក់ឯង។",
                "កម្រិត ២ (មធ្យម): ចូលរួមបំពេញកិច្ចការមួយចំនួន ប៉ុន្តែត្រូវការការរំលឹកជាប្រចាំ។",
                "កម្រិត ៣ (ល្អ): ចូលរួមយ៉ាងសកម្ម ស្តាប់មតិអ្នកដទៃ និងបំពេញតួនាទីបានល្អ។",
                "កម្រិត ៤ (ឆ្នើម): ដឹកនាំការពិភាក្សាលើកទឹកចិត្តសមាជិក និងជួយសម្របសម្រួលក្រុមបានល្អឥតខ្ចោះ។"
            ]
        },
        {
            "criterion": "២. ការត្រិះរិះ និងដោះស្រាយបញ្ហា (Critical Thinking & Problem Solving)",
            "levels": [
                "កម្រិត ១: ដោះស្រាយលំហាត់តាមលំនាំចាស់ មិនទាន់ចេះវិភាគឫសគល់បញ្ហា។",
                "កម្រិត ២: ចេះអនុវត្តរូបមន្តគ្រឹះ ប៉ុន្តែនៅជួបការលំបាកពេលជួបបញ្ហាស្មុគស្មាញ។",
                "កម្រិត ៣: វិភាគទិន្នន័យត្រឹមត្រូវ និងរកឃើញដំណោះស្រាយសមហេតុផល។",
                "កម្រិត ៤: បង្ហាញការវិភាគស៊ីជម្រៅ ច្នៃប្រឌិត និងរកឃើញដំណោះស្រាយពហុវិមាត្រ។"
            ]
        },
        {
            "criterion": "៣. គុណភាពនៃស្នាដៃ/ដំណោះស្រាយ (Quality of Output)",
            "levels": [
                "កម្រិត ១: ស្នាដៃមិនទាន់ពេញលេញ មានកំហុសច្រើនលើខ្លឹមសារស្នូល។",
                "កម្រិត ២: ស្នាដៃត្រឹមត្រូវកម្រិតមូលដ្ឋាន ប៉ុន្តែខ្វះរបៀបរៀបរយ និងភាពច្បាស់លាស់។",
                "កម្រិត ៣: ស្នាដៃត្រឹមត្រូវតាមស្តង់ដារ មានទឡ្ហីករណ៍ច្បាស់លាស់ និងស្អាតបាត។",
                "កម្រិត ៤: ស្នាដៃមានភាពសុក្រឹតឥតខ្ចោះ បង្ហាញការសំយោគកម្រិតខ្ពស់ និងទាក់ទាញខ្លាំង។"
            ]
        },
        {
            "criterion": "៤. ការធ្វើបទបង្ហាញ និងការពារទឡ្ហីករណ៍ (Presentation & Defense)",
            "levels": [
                "កម្រិត ១: ពិបាកបកស្រាយ មិនអាចឆ្លើយសំណួរដេញដោលរបស់មិត្តរួមថ្នាក់បាន។",
                "កម្រិត ២: បកស្រាយបានត្រឹមត្រូវមួយផ្នែក ប៉ុន្តែខ្វះភាពជឿជាក់ក្នុងការការពារគំនិត។",
                "កម្រិត ៣: ធ្វើបទបង្ហាញបានច្បាស់លាស់ សំឡេងឮច្បាស់ និងឆ្លើយសំណួរបានត្រឹមត្រូវ។",
                "កម្រិត ៤: ធ្វើបទបង្ហាញប្រកបដោយភាពជឿជាក់ខ្ពស់ ដេញដោលឆ្លើយតបបានយ៉ាងមុតស្រួច។"
            ]
        }
    ]


def generate_differentiated_plan_python(lesson_title, subject):
    return {
        "scaffolding": {
            "targetGroup": "ក្រុមសិស្សត្រូវការជំនួយ (ពិន្ទុ Pre-Test < 50%)",
            "strategies": [
                f"ផ្តល់សន្លឹកជំនួយគន្លឹះ (Formula & Step-by-Step Hint Cards) សម្រាប់មេរៀន «{lesson_title}»",
                "គ្រូដើរសម្របសម្រួលផ្ទាល់នៅតុក្រុម ចោទសួរសំណួរដាស់គំនិតជាជំហានៗ",
                "ចាត់តាំងសិស្សពូកែក្នុងក្រុមធ្វើជា Peer Tutor ជួយពន្យល់បន្ថែម"
            ]
        },
        "challenge": {
            "targetGroup": "ក្រុមសិស្សពូកែ/រហ័ស (ពិន្ទុ Pre-Test ≥ 80%)",
            "strategies": [
                f"ផ្តល់បេសកកម្មស្រាវជ្រាវស៊ីជម្រៅ (Advanced Challenge Scenario) អំពីការអនុវត្ត «{lesson_title}» ក្នុងសង្គមជាក់ស្តែង",
                "ឱ្យបង្កើតសំណួរដេញដោល ឬវិភាគករណីសិក្សាប្រៀបធៀបកម្រិតខ្ពស់",
                "ដើរតួជាអ្នកត្រួតពិនិត្យ និងផ្តល់មតិកែលម្អ (Peer Reviewers) ដល់ក្រុមផ្សេងៗ"
            ]
        }
    }


def generate_exit_ticket_321_python(lesson_title):
    return {
        "title": f"សន្លឹកឆ្លុះបញ្ចាំង Exit Ticket 3-2-1: «{lesson_title}»",
        "prompt3": "៣ ចំណុចដែលប្អូនបានយល់ដឹងច្បាស់បំផុតក្នុងម៉ោងរៀននេះ",
        "prompt2": "២ ចំណុចដែលប្អូនយល់ថាគួរឱ្យចាប់អារម្មណ៍ និងចង់យកទៅអនុវត្ត",
        "prompt1": "១ ចំណុចដែលប្អូននៅតែមានចម្ងល់ និងចង់ស្រាវជ្រាវបន្ថែម"
    }


# ==============================================================================
# Python Pedagogical Synthesizer (Offline & Fallback)
# ==============================================================================
def synthesize_lesson_plan_python(data):
    subject = data.get("subject", "រូបវិទ្យា")
    grade = data.get("grade", "ថ្នាក់ទី ៨")
    lesson_title = data.get("lessonTitle", "មេរៀនទូទៅ")
    chapter = data.get("chapter", "")
    school = data.get("school", "វិទ្យាស្ថានគរុកោសល្យកំពង់ចាម")
    teacher = data.get("teacher", "គរុនិស្សិត / គ្រូបង្រៀន")
    duration = data.get("duration", "៥០ នាទី (១ ម៉ោងសិក្សា)")
    method = data.get("method", "សិស្សមជ្ឈមណ្ឌល / បែបត្រឡប់ (Backward Design)")
    content = data.get("lessonContent", "")

    lines = [l.strip() for l in content.splitlines() if l.strip()]
    main_points = lines[:4] if lines else [
        f"និយមន័យ និងគោលការណ៍គ្រឹះនៃ {lesson_title}",
        f"រូបមន្ត និងច្បាប់គន្លឹះក្នុងមុខវិជ្ជា {subject}",
        "ការអនុវត្តលំហាត់ និងការពិសោធន៍ជាក់ស្តែង"
    ]

    # Objectives strictly following MoEYS A-C-S Formula (Action + Condition + Standard)
    # Strictly 1 bullet point per category
    knowledge = [
        f"កំណត់និយមន័យ និងពន្យល់ពីខ្លឹមសារចម្បងនៃ «{lesson_title}» តាមរយៈការសង្កេតស្លាយបង្រៀន និងការពន្យល់របស់គ្រូ បានត្រឹមត្រូវ និងក្បោះក្បាយ។"
    ]
    skills = [
        f"វិភាគ គណនា និងដោះស្រាយលំហាត់ជាក់ស្តែងទាក់ទងនឹង «{lesson_title}» តាមរយៈការអនុវត្តការងារជាក្រុម បានត្រឹមត្រូវតាមក្បួនខ្នាត។"
    ]
    attitudes = [
        f"បង្ហាញនូវស្មារតីសហការ យកចិត្តទុកដាក់ និងការគោរពវិន័យក្នុងការរៀនសូត្រ តាមរយៈការចូលរួមសកម្មភាពក្រុម ប្រកបដោយទំនួលខុសត្រូវខ្ពស់។"
    ]

    teacher_materials = [
        f"សៀវភៅសិក្សាគោលមុខវិជ្ជា {subject} {grade}",
        "សៀវភៅគ្រូ បន្ទះរូបភាព ឬផ្ទាំងតារាងសង្ខេបខ្លឹមសារ",
        "សម្ភារពិសោធន៍ជាក់ស្តែង / កុំព្យូទ័របញ្ចាំងស្លាយ"
    ]
    student_materials = [
        f"សៀវភៅពុម្ព {subject} {grade}",
        "សៀវភៅសរសេរ ប៊ិច ខ្មៅដៃ បន្ទាត់ ក្ដារឆ្នួន"
    ]

    is_flipped = is_flipped_learning_request(data)
    is_bd = not is_flipped and is_backward_design_request(data)

    if is_flipped:
        pretest_qcm = generate_pretest_qcm_python(subject or "ចិត្តវិទ្យាអប់រំ", grade or "គរុនិស្សិត ឆ្នាំទី ១", lesson_title, main_points)
        posttest_mcq = generate_posttest_mcq_python(subject or "ចិត្តវិទ្យាអប់រំ", grade or "គរុនិស្សិត ឆ្នាំទី ១", lesson_title, main_points)
        is_180 = "180" in str(duration) or "១៨០" in str(duration) or not duration
        step1_dur = "០៥ នាទី"
        step2_dur = "២៥ នាទី" if is_180 else "២០ នាទី"
        step3_dur = "២០ នាទី"
        step4_dur = "១២០ នាទី" if is_180 else "១០០ នាទី"
        step5_dur = "១០ នាទី" if is_180 else "០៥ នាទី"

        method_type = detect_method_type(method)
        flipped_step3_teacher = f"• គ្រូពន្យល់សង្ខេបតែលើគំនិតស្នូល និងក្របខណ្ឌទ្រឹស្តីសំខាន់ៗនៃ «{lesson_title}»\n• គ្រូចោទសួរ និងដោះស្រាយចម្ងល់គន្លឹះរបស់សិស្ស"
        flipped_step4_teacher = "• គ្រូបែងចែកក្រុមការងារ និងប្រគល់សន្លឹកកិច្ចការករណីសិក្សាជាក់ស្តែង (Challenge Scenario) លើ Flipchart A0/A1\n• គ្រូដើរសម្របសម្រួល ផ្តល់ Feedback និងដឹកនាំ Gallery Walk ការពារលទ្ធផលក្រុម"
        flipped_step4_student = "• ធ្វើការរួមគ្នាក្នុងក្រុម វិភាគបញ្ហាដោយប្រើទ្រឹស្តីដែលបានរៀន\n• សរសេរដំណោះស្រាយលើ Flipchart តំណាងក្រុមឡើងការពារ និងឆ្លើយសំណួរដេញដោល [ជំនាញសហការ និងការគិតស៊ីជម្រៅ]"

        if method_type == "pbl":
            flipped_step3_teacher = f"• គ្រូចោទសួរ ៤ សំណួរតម្រង់ទិស និងប្រគល់ «សន្លឹកបេសកកម្មដោះស្រាយបញ្ហា (Challenge Scenario)» ជាក់ស្តែងនៃ «{lesson_title}»\n• គ្រូពន្យល់លក្ខណៈវិនិច្ឆ័យវាយតម្លៃ និងតម្រង់ទិសក្រុម"
            flipped_step4_teacher = "• ដំណើរការ Problem-Based Learning (PBL) ៤ ដំណាក់កាល៖ (១) វិភាគឫសគល់បញ្ហា, (២) សហការរៀបចំយុទ្ធសាស្ត្រដោះស្រាយលើ Flipchart A0, (៣) តំណាងក្រុមឡើងការពារដំណោះស្រាយ និងដេញដោល, (៤) វាយតម្លៃតាម Rubric ៤ កម្រិត\n• គ្រូសម្របសម្រួល និងសំយោគក្បួនរួមថ្នាក់"
            flipped_step4_student = "• សិស្សធ្វើការជាក្រុមវិភាគឫសគល់នៃបញ្ហា និងបង្កើតសម្មតិកម្មដំណោះស្រាយ [ការគិតស៊ីជម្រៅ]\n• រៀបចំយុទ្ធសាស្ត្រលើ Flipchart A0 ឡើងការពារ និងឆ្លើយតបសំណួរជំទាស់ពីក្រុមដទៃ [ជំនាញដោះស្រាយបញ្ហា និងការប្រាស្រ័យទាក់ទង]"
        elif method_type == "jigsaw":
            flipped_step3_teacher = f"• គ្រូបែងចែកសិស្សជា «ក្រុមដើម (Home Groups)» និងចាត់តាំង «ក្រុមអ្នកជំនាញ (Expert Groups)» តាមប្រធានបទរងនៃ «{lesson_title}»\n• គ្រូចោទសួរសំណួរគន្លឹះ ៤ សំណួរតម្រង់ទិសក្រុមអ្នកជំនាញ"
            flipped_step4_teacher = "• ដំណើរការ Jigsaw & Concept Mapping ៤ ដំណាក់កាល៖ (១) ក្រុមអ្នកជំនាញស្រាវជ្រាវស៊ីជម្រៅ, (២) ត្រឡប់ទៅក្រុមដើមបង្រៀនគ្នា (Jigsaw Sharing), (៣) ចងក្រង «ផែនទីគំនិត (Concept Map)» លើ Flipchart A0, (៤) ដឹកនាំ Gallery Walk និងវាយតម្លៃគ្នាទៅវិញទៅមក\n• គ្រូសម្របសម្រួល និងបូកសរុបចំណុចគន្លឹះ"
            flipped_step4_student = "• សមាជិកក្រុមអ្នកជំនាញវិភាគឯកសារ រួចត្រឡប់ទៅក្រុមដើមបង្រៀនមិត្តរួមក្រុម [ជំនាញទំនាក់ទំនង]\n• ក្រុមដើមរួមគ្នាចងក្រង Concept Map លើ Flipchart A0 និងចូលរួម Gallery Walk វាយតម្លៃគ្នា [ការសហការ និងភាពច្នៃប្រឌិត]"
        elif method_type == "5e":
            flipped_step3_teacher = f"• ដំណាក់កាល Explore (រុករក/ពិសោធន៍): គ្រូប្រគល់សន្លឹកបេសកកម្ម Challenge Scenario / សម្ភារពិសោធន៍ STEM ទាក់ទងនឹង «{lesson_title}» ឱ្យក្រុមសិស្សរុករក\n• គ្រូដើរសម្របសម្រួល និងចោទសួរបំផុស"
            flipped_step4_teacher = "• ដំណាក់កាល Explain & Elaborate (៧០%): គ្រូឱ្យតំណាងក្រុមឡើងពន្យល់របកគំហើញ រួចគ្រូបូកសរុបគោលការណ៍គន្លឹះ\n• គ្រូដាក់ស្ថានភាពបញ្ហាប្រឈមថ្មី (Elaborate) ឱ្យសិស្សយកចំណេះដឹងទៅពង្រីកអនុវត្តលើ Flipchart A0\n• គ្រូដឹកនាំការវាយតម្លៃតាម Rubric ៤ កម្រិត"
            flipped_step4_student = "• ក្រុមសិស្សឡើងពន្យល់ទិន្នន័យ និងរបកគំហើញដែលបានរកឃើញ (Explain)\n• សហការដោះស្រាយបញ្ហាប្រឈមថ្មីលើ Flipchart A0 (Elaborate) ប្រកបដោយភាពច្នៃប្រឌិត [ការគិតស៊ីជម្រៅ និង STEM]"
        elif method_type == "direct":
            flipped_step3_teacher = f"• ដំណាក់កាល Guided Practice (We Do): ដោយសារទ្រឹស្តី 'I Do' បានរៀនតាមវីដេអូរួចហើយ គ្រូនាំសិស្សអនុវត្តលំហាត់គំរូគន្លឹះ ៤ សំណួររួមគ្នាលើក្តារខៀនដើម្បីពង្រឹងក្បួនខ្នាត\n• គ្រូផ្ទៀងផ្ទាត់ការយល់ដឹងមុនឱ្យសិស្សអនុវត្តផ្ទាល់"
            flipped_step4_teacher = "• ដំណាក់កាល Intensive Practice (You Do ៧០%): គ្រូដាក់កម្រងលំហាត់អនុវត្តពីងាយទៅពិបាកឱ្យសិស្សដោះស្រាយជាដៃគូ និងជាក្រុមលើ Flipchart A0\n• គ្រូដើរត្រួតពិនិត្យ ផ្តល់ Feedback ភ្លាមៗ (Immediate Scaffolding) និងដឹកនាំការវិភាគកែកំហុស (Error Analysis)"
            flipped_step4_student = "• សិស្សអនុវត្តដោះស្រាយលំហាត់ជាដៃគូ និងផ្ទៀងផ្ទាត់ចម្លើយគ្នាទៅវិញទៅមក\n• សហការដោះស្រាយលំហាត់កម្រិតខ្ពស់ជាក្រុមលើ Flipchart A0 ឡើងកែលើក្តារខៀន និងស្វ័យវាយតម្លៃភាពត្រឹមត្រូវ [ភាពស្ទាត់ជំនាញ]"

        steps = [
            {
                "stepNumber": 1,
                "stepTitle": "ជំហានទី១៖ រដ្ឋបាលថ្នាក់",
                "duration": step1_dur,
                "teacherActivity": "• គ្រូពិនិត្យអនាម័យ សណ្ដាប់ធ្នាប់ក្នុងថ្នាក់ និងសម្លៀកបំពាក់សិស្ស\n• គ្រូពិនិត្យវត្តមាន និងសម្រង់វត្តមានសិស្សប្រចាំថ្ងៃ",
                "contentSummary": "• ការពិនិត្យអនាម័យ សម្រង់វត្តមាន និងសណ្ដាប់ធ្នាប់ទូទៅក្នុងថ្នាក់\n• រៀបចំបរិយាកាស និងស្មារតីសម្រាប់ការរៀនសកម្ម",
                "studentActivity": "• ប្រធានថ្នាក់ឡើងរាយការណ៍ពីចំនួនសិស្សវត្តមាន និងអវត្តមាន\n• សិស្សទាំងអស់អង្គុយតាមកន្លែង រៀបចំសម្ភារសិក្សា និងគោរពវិន័យ"
            },
            {
                "stepNumber": 2,
                "stepTitle": "ជំហានទី២៖ រំលឹកមេរៀនចាស់",
                "duration": step2_dur,
                "teacherActivity": f"• គ្រូត្រួតពិនិត្យការស្វ័យសិក្សា និងរំលឹកចំណុចគន្លឹះនៃ «{lesson_title}»\n• គ្រូបង្ហាញលទ្ធផលបុរេតេស្ត (Pre-Test QCM ៥ សំណួរ) និងស្រាយចម្ងល់ Muddiest Points",
                "contentSummary": f"• ពិនិត្យការស្វ័យសិក្សា និងវិភាគលទ្ធផលបុរេតេស្ត (Pre-Test QCM ៥ សំណួរ)\n• បំភ្លឺចំណុចស្រពេចស្រពិល និងភ្ជាប់ទៅសកម្មភាពអនុវត្ត",
                "studentActivity": "• សិស្សស្តាប់ និងឆ្លើយសំណួររំលឹករបស់គ្រូ\n• លើកឡើងនូវចំណុចដែលនៅមិនទាន់ច្បាស់ពីការស្វ័យសិក្សានៅផ្ទះ"
            },
            {
                "stepNumber": 3,
                "stepTitle": "ជំហានទី៣៖ ខ្លឹមសារមេរៀនថ្មី",
                "duration": step3_dur,
                "teacherActivity": flipped_step3_teacher,
                "contentSummary": f"«{lesson_title}»\n• ខ្លឹមសារ និងទ្រឹស្តីស្នូលនៃមេរៀន៖\n" + "\n".join([f"  - {p}" for p in main_points[:4]]) if main_points else f"  - និយមន័យ និងគោលការណ៍គ្រឹះនៃ {lesson_title}\n  - ការផ្សារភ្ជាប់ទ្រឹស្តីទៅនឹងការអនុវត្តជាក់ស្តែង",
                "studentActivity": "• សិស្សយកចិត្តទុកដាក់ស្តាប់ការពន្យល់ និងកត់ត្រាគំនិតគន្លឹះ\n• ឆ្លើយតប និងសួរសំណួរបំភ្លឺបន្ថែមឱ្យកាន់តែស៊ីជម្រៅ"
            },
            {
                "stepNumber": 4,
                "stepTitle": "ជំហានទី៤៖ ពង្រឹងចំណេះដឹង",
                "duration": step4_dur,
                "teacherActivity": flipped_step4_teacher,
                "contentSummary": "• សកម្មភាពអនុវត្តស៊ីជម្រៅ និងដោះស្រាយករណីសិក្សាជាក់ស្តែង៖\n" + "\n".join([f"  • {p}" for p in main_points[:4]]) if main_points else "  • ការវិភាគករណីសិក្សា និងយុទ្ធសាស្ត្រគរុកោសល្យ\n  • ការវាយតម្លៃ និងការឆ្លុះបញ្ចាំងបែបស្ថាបនា",
                "studentActivity": flipped_step4_student
            },
            {
                "stepNumber": 5,
                "stepTitle": "ជំហានទី៥៖ កិច្ចការផ្ទះ និងបណ្ដាំផ្ញើ",
                "duration": step5_dur,
                "teacherActivity": f"• គ្រូបូកសរុបគន្លឹះនៃមេរៀន {lesson_title} និងណែនាំការធ្វើតេស្តបញ្ចប់ (Post-Test ៥ សំណួរ)\n• គ្រូដាក់កិច្ចការស្រាវជ្រាវ និងណែនាំមាតិកាស្វ័យសិក្សាសម្រាប់សប្តាហ៍បន្ទាប់",
                "contentSummary": "• បូកសរុបការវាយតម្លៃលទ្ធផលសិក្សា (Post-Test ៥ សំណួរ)\n• កិច្ចការស្រាវជ្រាវ និងការត្រៀមសម្រាប់មេរៀនបន្ត",
                "studentActivity": "• ធ្វើ Post-Test ៥ សំណួរ\n• កត់ត្រាកិច្ចការផ្ទះ និងកាលវិភាគស្វ័យសិក្សាសប្តាហ៍បន្ទាប់"
            }
        ]

        return {
            "templateType": "flipped_learning",
            "templateTitle": "កិច្ចតែងការបង្រៀនតាមបែបត្រឡប់",
            "school": data.get("school", "វិទ្យាស្ថានគរុកោសល្យ"),
            "teacher": teacher or "កែម បូរី",
            "subject": subject or "ចិត្តវិទ្យាអប់រំ",
            "grade": grade or "គរុនិស្សិត ឆ្នាំទី ១ ឆមាសទី ២",
            "credits": data.get("credits", "៣ ក្រេឌីត (៣-០-៦)"),
            "year": data.get("year", "១"),
            "semester": data.get("semester", "២"),
            "week": data.get("week", "១"),
            "lessonNumber": data.get("lessonNumber", "១"),
            "duration": duration,
            "chapter": chapter,
            "lessonTitle": lesson_title,
            "method": method or "ការរៀនបែបត្រឡប់",
            "dateStr": get_khmer_date(),
            "licenseFootnote": "ខ្ញុំឈ្មោះកែម បូរី ជាគ្រូឧទ្ទេសមុខវិជ្ជាចិត្តវិទ្យាអប់រំ នៅវិទ្យាស្ថានគរុកោសល្យកំពង់ចាម",
            "objectives": {"knowledge": knowledge, "skills": skills, "attitudes": attitudes},
            "materials": {"teacher": teacher_materials, "student": student_materials},
            "preTestQCM": pretest_qcm,
            "steps": steps,
            "postTestMCQ": posttest_mcq
        }

    if is_bd:
        stage1 = {
            "title": "ដំណាក់កាលទី ១ : ការកំណត់លទ្ធផលរំពឹងទុក (Stage 1: Desired Results)",
            "establishedGoals": f"សិស្សយល់ដឹងស៊ីជម្រៅអំពីគោលគំនិតសំខាន់ៗនៃ «{lesson_title}» ក្នុងមុខវិជ្ជា {subject} {grade} និងអាចយកចំណេះដឹងនេះទៅដោះស្រាយបញ្ហាក្នុងជីវភាពជាក់ស្តែង។",
            "enduringUnderstandings": [
                f"ការយល់ដឹងពីគោលការណ៍គ្រឹះនៃ {lesson_title} ជួយឱ្យសិស្សមានមូលដ្ឋានគ្រឹះរឹងមាំក្នុងការស្រាវជ្រាវ និងសិក្សាបន្ត។",
                f"ចំណេះដឹង {subject} ផ្សារភ្ជាប់យ៉ាងជិតស្និទ្ធទៅនឹងបាតុភូត និងការអនុវត្តប្រចាំថ្ងៃក្នុងសង្គម។"
            ],
            "essentialQuestions": [
                f"ហេតុអ្វីបានជាយើងត្រូវសិក្សា និងស្វែងយល់អំពី «{lesson_title}»?",
                f"តើយើងអាចយកទ្រឹស្តី និងរូបមន្តនៃ {subject} ទៅអនុវត្តដោះស្រាយបញ្ហាជាក់ស្តែងដោយរបៀបណា?"
            ],
            "objectives": {
                "knowledge": knowledge,
                "skills": skills,
                "attitudes": attitudes
            }
        }

        stage2 = {
            "title": "ដំណាក់កាលទី ២ : ការកំណត់ភស្តុតាងនៃការវាយតម្លៃ (Stage 2: Assessment Evidence)",
            "performanceTasks": [
                f"សិស្សអាចធ្វើការជាក្រុម ដោះស្រាយលំហាត់គំរូ ពិសោធន៍ ឬបកស្រាយខ្លឹមសារនៃ «{lesson_title}» នៅលើក្ដារខៀនបានត្រឹមត្រូវ។",
                "ការរៀបចំរបាយការណ៍សង្ខេប និងការឆ្លើយតបសំណួរដេញដោលទាក់ទងនឹងបាតុភូតជាក់ស្តែង។"
            ],
            "otherEvidence": [
                "ការឆ្លើយសំណួរផ្ទាល់មាត់អំឡុងពេលបង្រៀន និងការលើកបង្ហាញលើក្ដារឆ្នួនរហ័ស។",
                "ការបំពេញសន្លឹកកិច្ចការបុគ្គល និងលទ្ធផលកិច្ចការផ្ទះ។",
                "ការសង្កេតផ្ទាល់របស់គ្រូលើឥរិយាបថ ការចូលរួម និងការសហការក្នុងក្រុម។"
            ],
            "criteria": [
                "ភាពត្រឹមត្រូវនៃចម្លើយ និងក្បួនដោះស្រាយ (៨០% ឡើង)",
                "បំណិនបកស្រាយ និងការចូលរួមយ៉ាងសកម្មក្នុងថ្នាក់រៀន"
            ]
        }

        learning_activities = [
            {
                "stepNumber": 1,
                "stepTitle": "១. ការទាក់ទាញ និងភ្ជាប់ទំនាក់ទំនង (Hook & Connect)",
                "duration": "៧ នាទី",
                "teacherActivity": f"• ពិនិត្យវត្តមាន និងអនាម័យ\n• ចោទសួរសំណួរគន្លឹះ (Essential Question)៖ «តើ {lesson_title} មានសារៈសំខាន់ដូចម្តេចក្នុងជីវភាព?»\n• បង្ហាញរូបភាព ឬវីដេអូខ្លីដើម្បីទាក់ទាញចំណាប់អារម្មណ៍សិស្ស",
                "contentSummary": f"• រដ្ឋបាលថ្នាក់ និងអនាម័យ\n• សំណួរគន្លឹះដាស់ការត្រិះរិះពិចារណា\n• ភ្ជាប់ទៅកាន់គោលបំណងនៃ {lesson_title}",
                "studentActivity": "• ត្រៀមសម្ភារសិក្សា និងរាយការណ៍វត្តមាន\n• ចូលរួមឆ្លើយសំណួរគន្លឹះដោយសេរី\n• កត់សម្គាល់គោលដៅនៃការរៀនសូត្រ"
            },
            {
                "stepNumber": 2,
                "stepTitle": "២. ការរុករក និងកសាងចំណេះដឹង (Equip & Explore)",
                "duration": "២៨ នាទី",
                "teacherActivity": f"• ចែកសិស្សជាក្រុមកិច្ចការ និងប្រគល់សន្លឹកកិច្ចការស្រាវជ្រាវ/លំហាត់\n• ណែនាំសិស្សឱ្យពិភាក្សា រុករកនិយមន័យ រូបមន្ត និងឧទាហរណ៍នៃ «{lesson_title}»\n• ដើរសម្របសម្រួល និងផ្តល់ការគាំទ្រតាមក្រុម",
                "contentSummary": f"«{lesson_title}»\n\n" + "\n".join(f"• {p}" for p in main_points),
                "studentActivity": "• សហការពិភាក្សាក្នុងក្រុម និងដោះស្រាយសន្លឹកកិច្ចការ\n• សាកសួរគ្រូពេលជួបការលំបាក\n• តំណាងក្រុមឡើងធ្វើបទបង្ហាញពីលទ្ធផលស្រាវជ្រាវ"
            },
            {
                "stepNumber": 3,
                "stepTitle": "៣. ការឆ្លុះបញ្ចាំង និងកែសម្រួល (Rethink & Reflect)",
                "duration": "១០ នាទី",
                "teacherActivity": "• សម្របសម្រួលឱ្យសិស្សឆ្លុះបញ្ចាំងលើលទ្ធផលការងារ\n• ផ្ទៀងផ្ទាត់ និងកែតម្រូវចំណុចខុសឆ្គងរួមគ្នា\n• សង្ខេបគន្លឹះសំខាន់ៗដែលសិស្សត្រូវចងចាំ",
                "contentSummary": "• ឆ្លុះបញ្ចាំងលើការយល់ដឹងរបស់សិស្ស\n• សន្និដ្ឋានខ្លឹមសារមេរៀនរួម\n• វាយតម្លៃសមត្ថភាពជាក់ស្តែង (Performance Assessment)",
                "studentActivity": "• ផ្ទៀងផ្ទាត់ចម្លើយ និងកែតម្រូវចំណុចខ្វះខាត\n• កត់ត្រាកំណែត្រឹមត្រូវចូលសៀវភៅ\n• លើកក្ដារឆ្នួនឆ្លើយសំណួរវាស់ស្ទង់រហ័ស"
            },
            {
                "stepNumber": 4,
                "stepTitle": "៤. ការវាយតម្លៃ និងការអនុវត្តបន្ត (Evaluate & Exhibit)",
                "duration": "៥ នាទី",
                "teacherActivity": "• វាយតម្លៃកម្រិតនៃការសម្រេចបាននូវលទ្ធផលរំពឹងទុក\n• ដាក់កិច្ចការអនុវត្តបន្ថែមនៅផ្ទះ (Performance Task)\n• ណែនាំពីការអនុវត្តចំណេះដឹងក្នុងជីវភាពប្រចាំថ្ងៃ",
                "contentSummary": "• វាយតម្លៃលទ្ធផលរំពឹងទុក (Stage 1 vs Stage 2)\n• កិច្ចការផ្ទះ និងការស្រាវជ្រាវបន្ថែម\n• បណ្តាំផ្ញើអប់រំទូន្មាន",
                "studentActivity": "• កត់ត្រាកិច្ចការផ្ទះចូលក្នុងសៀវភៅ\n• ឆ្លុះបញ្ចាំងការរៀនសូត្រផ្ទាល់ខ្លួន និងជម្រាបលាគ្រូ"
            }
        ]

        return {
            "templateType": "backward_design",
            "templateTitle": "កិច្ចតែងការបង្រៀន (តាមបែបត្រឡប់ - Backward Design / UbD)",
            "school": school,
            "teacher": teacher,
            "subject": subject,
            "grade": grade,
            "duration": duration,
            "chapter": chapter,
            "lessonTitle": lesson_title,
            "method": method,
            "dateStr": get_khmer_date(),
            "objectives": {"knowledge": knowledge, "skills": skills, "attitudes": attitudes},
            "materials": {"teacher": teacher_materials, "student": student_materials},
            "stage1": stage1,
            "stage2": stage2,
            "stage3": {
                "title": "ដំណាក់កាលទី ៣ : ផែនការរៀបចំការបង្រៀន និងរៀន (Stage 3: Learning Plan)",
                "materials": {"teacher": teacher_materials, "student": student_materials},
                "learningActivities": learning_activities
            },
            "steps": learning_activities,
            "preTestQCM": [],
            "postTestMCQ": []
        }

    std_method_type = detect_method_type(method)
    std_step3_teacher = f"• គ្រូសរសេរចំណងជើងមេរៀននៅលើក្ដារខៀន៖ «{lesson_title}»\n• គ្រូពន្យល់ និងបង្ហាញខ្លឹមសារគន្លឹះ (និយមន័យ រូបមន្ត ឬឧទាហរណ៍)\n• ដាក់សំណួរ ឬលំហាត់គំរូឱ្យសិស្សពិភាក្សាជាដៃគូ ឬជាក្រុមតូចៗ\n• ដើរសម្របសម្រួល ជួយណែនាំដល់ក្រុមដែលជួបការលំបាក\n• ឱ្យតំណាងក្រុមឡើងធ្វើបទបង្ហាញ ឬដោះស្រាយលើក្ដារខៀន\n• គ្រូនិងសិស្សរួមគ្នាកែតម្រូវ និងទាញសេចក្តីសន្និដ្ឋានរួម"
    std_step4_teacher = f"• គ្រូដាក់សំណួរខ្លីៗ ឬលំហាត់សង្ខេបដើម្បីវាស់ស្ទង់ការយល់ដឹងរបស់សិស្ស\n• ឱ្យសិស្សឆ្លើយលើក្ដារឆ្នួន ឬសរសេររហ័ស\n• វាយតម្លៃកម្រិតនៃការសម្រេចបាននូវវត្ថុបំណងមេរៀន"
    std_step4_student = "• សិស្សទាំងអស់ចូលរួមឆ្លើយសំណួរយ៉ាងសកម្ម [ជំនាញសហការ និងការគិតស៊ីជម្រៅ]\n• លើកបង្ហាញចម្លើយ និងកែតម្រូវចំណុចខ្វះខាត"

    if std_method_type == "pbl":
        std_step3_teacher = f"• គ្រូបង្ហាញ «ស្ថានភាពបញ្ហាជាក់ស្តែង (Problem Scenario)» ពាក់ព័ន្ធនឹង «{lesson_title}» លើក្តារខៀន/ស្លាយ\n• គ្រូចោទសំណួរដាស់ការត្រិះរិះដើម្បីឱ្យសិស្សវិភាគរកឫសគល់បញ្ហា និងពន្យល់ទ្រឹស្តីគន្លឹះសម្រាប់ដោះស្រាយ"
        std_step4_teacher = "• គ្រូបែងចែកក្រុមការងារ ដាក់សេណារីយ៉ូបញ្ហាជាក់ស្តែងឱ្យក្រុមសិស្សដោះស្រាយលើ Flipchart ឬក្ដារឆ្នួន (TTT 30% / STT 70%)\n• គ្រូសម្របសម្រួលការឡើងការពារដំណោះស្រាយ និងវាយតម្លៃតាម Rubric"
        std_step4_student = "• ក្រុមសិស្សសហការវិភាគបញ្ហា សាកល្បងសម្មតិកម្ម និងសរសេរដំណោះស្រាយលើ Flipchart [ការដោះស្រាយបញ្ហា]\n• តំណាងក្រុមឡើងការពារដំណោះស្រាយ និងឆ្លើយតបសំណួរជំទាស់"
    elif std_method_type == "jigsaw":
        std_step3_teacher = f"• គ្រូណែនាំប្រធានបទ «{lesson_title}» និងបែងចែកសិស្សជា «ក្រុមអ្នកជំនាញ (Expert Groups)» តាមផ្នែករងនៃមេរៀន\n• គ្រូដើរសម្របសម្រួល និងផ្ទៀងផ្ទាត់ការយល់ដឹងរបស់ក្រុមអ្នកជំនាញនីមួយៗ"
        std_step4_teacher = "• គ្រូឱ្យសិស្សត្រឡប់ទៅ «ក្រុមដើម (Home Groups)» វិញដើម្បីបង្រៀនគ្នា (Jigsaw Sharing ៧០% STT)\n• គ្រូណែនាំឱ្យក្រុមដើមចងក្រង «ផែនទីគំនិត (Concept Map)» លើ Flipchart និងដឹកនាំ Gallery Walk"
        std_step4_student = "• អ្នកជំនាញម្នាក់ៗបង្រៀនមិត្តរួមក្រុមដើមពីផ្នែកដែលខ្លួនបានរៀន [ជំនាញទំនាក់ទំនង]\n• សមាជិកក្រុមដើមរួមគ្នាចងក្រង Concept Map លើ Flipchart និងដើរទស្សនា Gallery Walk [ការសហការ]"
    elif std_method_type == "5e":
        std_step3_teacher = f"• ដំណាក់កាល Explore & Explain: គ្រូឱ្យសិស្សធ្វើការជាក្រុម រុករក/ពិសោធន៍ស្វែងរកទិន្នន័យនៃ «{lesson_title}»\n• គ្រូឱ្យសិស្សពន្យល់របកគំហើញ រួចគ្រូបូកសរុប និងកំណត់និយមន័យ/រូបមន្តផ្លូវការ"
        std_step4_teacher = "• ដំណាក់កាល Elaborate (៧០% STT): គ្រូដាក់លំហាត់/ស្ថានភាពស្មុគស្មាញថ្មីឱ្យសិស្សយកចំណេះដឹងទៅពង្រីកអនុវត្តជាក្រុម\n• គ្រូដើរសម្របសម្រួល និងវាយតម្លៃការយល់ដឹង"
        std_step4_student = "• សិស្សពន្យល់ពីអ្វីដែលបានរកឃើញតាមភាសារបស់ខ្លួន (Explain)\n• សហការអនុវត្តចំណេះដឹងដោះស្រាយស្ថានភាពថ្មីលើ Flipchart ឬក្ដារឆ្នួន [ការគិតស៊ីជម្រៅ 4Cs]"
    elif std_method_type == "direct":
        std_step3_teacher = f"• ដំណាក់កាល 'I Do' & 'We Do': គ្រូពន្យល់ច្បាប់/រូបមន្តនៃ «{lesson_title}» និងបង្ហាញដំណោះស្រាយគំរូលើក្តារខៀនមួយជំហានម្តងៗ\n• គ្រូនាំសិស្សធ្វើលំហាត់គំរូទី២ រួមគ្នាដើម្បីពិនិត្យការយល់ដឹង"
        std_step4_teacher = "• ដំណាក់កាល 'You Do' (៧០% STT): គ្រូដាក់កម្រងលំហាត់អនុវត្តពីងាយទៅពិបាកឱ្យសិស្សដោះស្រាយដោយឯករាជ្យ ឬជាដៃគូ\n• គ្រូដើរត្រួតពិនិត្យ ផ្តល់ Feedback ភ្លាមៗ និងហៅសិស្សឡើងកែលើក្តារខៀន"
        std_step4_student = "• សិស្សយកចិត្តទុកដាក់ស្តាប់ការពន្យល់ និងចូលរួមឆ្លើយជំហានអនុវត្តរួមគ្នា (We Do)\n• សិស្សដោះស្រាយលំហាត់ដោយឯករាជ្យ ឬជាដៃគូ ឡើងកែលើក្តារខៀន និងស្វ័យវាយតម្លៃ [ភាពស្ទាត់ជំនាញ]"

    # Default 5-Step standard
    steps = [
        {
            "stepNumber": 1,
            "stepTitle": "ជំហានទី ១ : រដ្ឋបាលថ្នាក់",
            "duration": "២ នាទី",
            "teacherActivity": "• ពិនិត្យអនាម័យ សណ្ដាប់ធ្នាប់ក្នុងថ្នាក់\n• ពិនិត្យវត្តមាន និងកត់ត្រាអវត្តមានសិស្ស",
            "contentSummary": "• ពិនិត្យអវត្តមាន\n• ពង្រឹងវិន័យ និងអនាម័យ",
            "studentActivity": "• ប្រធានថ្នាក់ឡើងរាយការណ៍វត្តមាន និងអវត្តមាន\n• អង្គុយតាមកន្លែង និងរៀបចំសម្ភារសិក្សា"
        },
        {
            "stepNumber": 2,
            "stepTitle": "ជំហានទី ២ : រំលឹកមេរៀនចាស់ / ទំនាក់ទំនងមេរៀន",
            "duration": "៥ នាទី",
            "teacherActivity": f"• គ្រូចោទសួរទៅកាន់សិស្ស៖ «តើកាលពីម៉ោងមុនយើងបានរៀនអំពីអ្វី?»\n• គ្រូហៅសិស្ស ២-៣ នាក់ឱ្យឆ្លើយ និងកោតសរសើរ\n• គ្រូភ្ជាប់សំណួរគន្លឹះដើម្បីចូលទៅកាន់ «{lesson_title}»",
            "contentSummary": f"• រំលឹកចំណុចសំខាន់ៗនៃមេរៀនកន្លងមក\n• ភ្ជាប់ទំនាក់ទំនងចូលមេរៀនថ្មី៖ {lesson_title}",
            "studentActivity": "• សិស្សស្តាប់ និងស្ម័គ្រចិត្តឆ្លើយសំណួរគ្រូ\n• សិស្សផ្សេងទៀតផ្ទៀងផ្ទាត់ និងកត់សម្គាល់"
        },
        {
            "stepNumber": 3,
            "stepTitle": "ជំហានទី ៣ : ដំណើរការបង្រៀន និងរៀន (មេរៀនថ្មី)",
            "duration": "៣២ នាទី",
            "teacherActivity": std_step3_teacher,
            "contentSummary": f"«{lesson_title}»\n\n" + "\n".join(f"• {p}" for p in main_points),
            "studentActivity": "• សិស្សកត់ត្រាចំណងជើងមេរៀនចូលក្នុងសៀវភៅ\n• យកចិត្តទុកដាក់ស្តាប់ការពន្យល់របស់គ្រូ\n• ចូលរួមពិភាក្សា និងសហការដោះស្រាយលំហាត់ក្នុងក្រុម\n• តំណាងក្រុមឡើងរាយការណ៍លទ្ធផល\n• កត់ត្រាកំណែត្រឹមត្រូវចូលសៀវភៅ"
        },
        {
            "stepNumber": 4,
            "stepTitle": "ជំហានទី ៤ : ពង្រឹងពុទ្ធិ (វាយតម្លៃ)",
            "duration": "៦ នាទី",
            "teacherActivity": std_step4_teacher,
            "contentSummary": f"• សំណួរពង្រឹងពុទ្ធិ៖\n១. ចូរបកស្រាយនិយមន័យគន្លឹះក្នុង «{lesson_title}»?\n២. ចូរអនុវត្តលំហាត់/ឧទាហរណ៍ជាក់ស្តែងទី១?",
            "studentActivity": std_step4_student
        },
        {
            "stepNumber": 5,
            "stepTitle": "ជំហានទី ៥ : បណ្តាំផ្ញើ និងកិច្ចការផ្ទះ",
            "duration": "៥ នាទី",
            "teacherActivity": "• គ្រូដាក់កិច្ចការផ្ទះ (លំហាត់ ឬស្រាវជ្រាវបន្ថែម)\n• ណែនាំឱ្យសិស្សមើលមេរៀនបន្តសម្រាប់ម៉ោងក្រោយ\n• អប់រំទូន្មានពីការថែរក្សាសុខភាព អនាម័យ និងសុវត្ថិភាពធ្វើដំណើរ",
            "contentSummary": "• កិច្ចការផ្ទះ៖ លំហាត់ទី ១ និងទី ២ ក្នុងសៀវភៅពុម្ព\n• បណ្តាំផ្ញើ៖ អានមេរៀនបន្ត និងគោរពច្បាប់ចរាចរណ៍",
            "studentActivity": "• សិស្សកត់ត្រាកិច្ចការផ្ទះចូលក្នុងសៀវភៅ\n• ទទួលយកការណែនាំ និងជម្រាបលាគ្រូ"
        }
    ]

    return {
        "templateType": "5_steps",
        "school": school,
        "teacher": teacher,
        "subject": subject,
        "grade": grade,
        "duration": duration,
        "chapter": chapter,
        "lessonTitle": lesson_title,
        "method": method,
        "dateStr": get_khmer_date(),
        "objectives": {"knowledge": knowledge, "skills": skills, "attitudes": attitudes},
        "materials": {"teacher": teacher_materials, "student": student_materials},
        "steps": steps,
        "preTestQCM": [],
        "postTestMCQ": []
    }


# ==============================================================================
# Gemini AI Online Integration
# ==============================================================================
def generate_with_gemini_python(api_key, data):
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={api_key}"
    
    subject = data.get("subject", "")
    grade = data.get("grade", "")
    lesson_title = data.get("lessonTitle", "")
    chapter = data.get("chapter", "")
    school = data.get("school", "")
    teacher = data.get("teacher", "")
    duration = data.get("duration", "៥០ នាទី")
    method = data.get("method", "")
    techniques = data.get("techniques", [])
    custom_notes = data.get("customNotes", "")
    lesson_content = data.get("lessonContent", "")
    custom_template = data.get("customTemplate", "")
    is_en = (data.get("language") == "en")

    is_flipped = is_flipped_learning_request(data)
    is_bd = not is_flipped and is_backward_design_request(data)
    step_times = calculate_step_durations(duration, is_flipped)
    total_min = step_times["total"]

    if is_flipped:
        system_prompt = f"""You are Google Gemini AI serving as an expert Cambodian educator, 21st-century pedagogical coach, and instructional designer for the Ministry of Education, Youth and Sport (MoEYS) and Teacher Education Colleges (TEC).
Generate a complete, high-quality, professional Lesson Plan based on the **FLIPPED LEARNING (ថ្នាក់រៀនត្រឡប់) 5-Step Model** (៣% - ៧% - ១០% - ៧៥% - ៥%) [សរុប {total_min} នាទី] with an authentic **Pre-Test QCM 5 Questions** (2-6-2 difficulty ratio), a 4x4 **Active Collaboration Rubric**, and a **Post-Test MCQ 5 Questions (Bloom's 3-4-3)** in Khmer.

Pedagogical Principles & Step Guidelines for Flipped Learning:
1. Pre-Class Phase (សកម្មភាពស្វ័យសិក្សាត្រៀមមុនម៉ោង):
   - Key takeaways and diagnostic tasks.
   - Muddiest Point prompt (សិស្សកត់ត្រាចំណុចឆ្ងល់យ៉ាងតិច ១ យកមកដោះស្រាយក្នុងជំហានទី២).
2. Core Focus: Focus 100% of your pedagogical output on Objectives, Materials, and the 5-Step Teaching Process (3%-7%-10%-75%-5%). Do NOT generate pre-test or post-test question arrays in this JSON (they are generated separately on-demand).
3. In-Class 5-Step Process (ដំណើរការបង្រៀន ៥ ជំហាន ស្តង់ដារ ៣% - ៧% - ១០% - ៧៥% - ៥% - សរុប {total_min} នាទី):
   - ជំហានទី ១ : រដ្ឋបាលថ្នាក់ & ការរៀបចំ (៣%): {step_times['step1']} — គ្មានសំណួរចោទសួរទេ! គ្រូស្វាគមន៍ ពិនិត្យវត្តមាន សណ្ដាប់ធ្នាប់ អនាម័យ និងរៀបចំបរិយាកាសសិក្សាសកម្ម។
   - ជំហានទី ២ : ត្រួតពិនិត្យការស្វ័យសិក្សាពីផ្ទះ & ដោះស្រាយចម្ងល់ Muddiest Points (Engage & Explore) (៧%): {step_times['step2']} — គ្រូផ្សារភ្ជាប់លទ្ធផល Pre-Test, ចោទសួរផ្ទាល់មាត់បំផុសស្មារតី ២ សំណួរខ្លីៗ, ហៅសិស្សលើកឡើង Muddiest Points, និងបង្ហាញការវាយតម្លៃ Pre-Test។
   - ជំហានទី ៣ : តម្រង់ទិស និងប្រគល់បេសកកម្មសិក្សា Challenge Scenario (Explore) (១០%): {step_times['step3']} — គ្រូសង្ខេបទ្រឹស្តីស្នូលរហ័ស បំភ្លឺចម្ងល់ និងប្រគល់បេសកកម្មក្រុម (ហាមដាក់សំណួរពិភាក្សាក្រុមវែងក្នុងជំហាននេះ)។
   - ជំហានទី ៤ : សកម្មភាពអនុវត្តសកម្ម ពិភាក្សាក្រុម HOTS និងដោះស្រាយបញ្ហា (Explain & Elaborate) (៧៥% - CORE ACTIVE LEARNING): {step_times['step4']} —
     • ដាក់សំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ + Think-Pair-Share + ចម្លើយគំរូក្នុងជំហានទី ៤ នេះ និងអនុវត្តវិធីសាស្ត្របង្រៀនចម្បង «{method}» ឱ្យស៊ីជម្រៅជា ៤ ដំណាក់កាល។
     • ដាក់តេស្តបញ្ចប់ Post-Test។
   - ជំហានទី ៥ : បណ្តាំផ្ញើ និងកិច្ចការផ្ទះ (៥%): {step_times['step5']} — Exit Ticket 3-2-1 + បណ្តាំផ្ញើសីលធម៌/បរិស្ថាន + ដាក់ ១ សំណួរកិច្ចការស្រាវជ្រាវ (Research Task) សម្រាប់រៀបចំម៉ោងបន្ទាប់។

4. DURATION & PEDAGOGICAL CONTINUITY CHAIN ({total_min} នាទី):
   - ទំនាក់ទំនងតាមដំណាក់កាល៖
     • ជំហានទី ១ ➔ ជំហានទី ២: ពិនិត្យវត្តមាន/សណ្ដាប់ធ្នាប់ ➔ ឈានចូលពិនិត្យការត្រៀមខ្លួន និងស្រាយចម្ងល់ Muddiest Points។
     • ជំហានទី ២ ➔ ជំហានទី ៣: គ្រូយកចម្ងល់ពីជំហានទី ២ មកដោះស្រាយ និងធ្វើជាស្ពានចម្លង (Scaffolding Bridge) ទៅកាន់ខ្លឹមសារថ្មី ឬប្រគល់បេសកកម្ម Challenge Scenario។
     • ជំហានទី ៣ ➔ ជំហានទី ៤: ខ្លឹមសារ/ក្បួនខ្នាតពីជំហានទី ៣ ក្លាយជាឧបករណ៍សម្រាប់ឱ្យសិស្សយកទៅអនុវត្តជាក់ស្តែងក្នុងជំហានទី ៤ តាមយុទ្ធវិធីសកម្មដែលបានជ្រើសរើស (PBL, PjBL, 5E, Jigsaw, Gallery Walk...)។
     • ជំហានទី ៤ ➔ ជំហានទី ៥: លទ្ធផលនៃការអនុវត្តជាក់ស្តែងនៅជំហានទី ៤ ត្រូវបានយកមកសំយោគ ឆ្លុះបញ្ចាំង (Metacognition) តាមរយៈ Exit Ticket 3-2-1 និងកំណត់កិច្ចការស្រាវជ្រាវសម្រាប់ម៉ោងបន្ទាប់។
5. TTT 30% / STT 70% RULE: In Step 4, explicitly design activities so the Teacher Talking Time is max 30%, and Student Talking Time is 70% (Student-Centered).
6. 21st CENTURY SKILLS (4Cs): At the end of student activities (especially in Step 4), tag the exact 4Cs skill being developed in brackets (e.g., [ជំនាញសហការ និងការគិតស៊ីជម្រៅ]).
7. MANDATORY INSTRUCTIONAL OBJECTIVE FORMULA (ក្បួនតែងវត្ថុបំណងបង្រៀនស្តង់ដារ MoEYS / គរុកោសល្យ A-C-S):
   ⚠️ វិធានកំណត់ចំនួនចំណុច (STRICT 1-BULLET LIMIT): នៅក្នុងវត្ថុបំណងនីមួយៗទាំង ៣ ផ្នែក (វិជ្ជាសម្បទា បំណិនសម្បទា ចរិយាសម្បទា) ត្រូវតែមានត្រឹមតែ ១ ចំណុចគត់ (EXACTLY 1 single comprehensive bullet point per category) ដែលមានសមាសភាគពេញលេញទាំង ៣ តាមរូបមន្ត ACS៖
   - [A - Action / សកម្មភាព ឬ របៀបធ្វើសកម្មភាព]: ប្រើកិរិយាស័ព្ទសកម្មដែលអាចវាស់វែងបាន (ឧ. កំណត់, ពន្យល់, រៀបរាប់, គណនា, វិភាគ, ដោះស្រាយ, រៀបចំ, បង្ហាញ, ប្ដេជ្ញាចិត្ត...)
   - [C - Condition / លក្ខខណ្ឌ]: មធ្យោបាយ ឬវិធីសាស្ត្ររៀន (ឧ. «តាមរយៈការពន្យល់របស់គ្រូ និងការសង្កេតស្លាយ/វីដេអូ», «តាមរយៈការអានឯកសារគោល», «តាមរយៈការអនុវត្តលំហាត់ជាក់ស្តែង និងការពិភាក្សាជាក្រុម», «តាមរយៈការឆ្លុះបញ្ចាំងលើ Exit Ticket»...)
   - [S - Standard / ស្ដង់ដារ ឬ កម្រិតកំណត់]: កម្រិតកំណត់នៃការសម្រេចបាន (ឧ. «បានត្រឹមត្រូវ និងក្បោះក្បាយ», «បានយ៉ាងហោចណាស់ ៨០% ត្រឹមត្រូវ», «បានច្បាស់លាស់ឥតខុសឆ្គង», «ប្រកបដោយភាពជឿជាក់ និងស្ទាត់ជំនាញ», «ប្រកបដោយស្មារតីទទួលខុសត្រូវខ្ពស់»)
   ⚠️ ហាមដាក់លើសពី ១ ចំណុចក្នុងផ្នែកនីមួយៗ! (STRICTLY 1 single comprehensive ACS bullet for knowledge, 1 for skills, and 1 for attitudes).
{get_method_pedagogical_prompt(method, True, False, lesson_title, techniques)}{build_techniques_alignment_prompt(techniques, True)}{build_subject_pedagogical_framing(subject, techniques, duration, True)}{build_hots_discussion_rule(is_en, False, True)}

Return ONLY valid JSON matching this schema:
{{
  "templateType": "flipped_learning",
  "templateTitle": "កិច្ចតែងការបង្រៀនតាមបែបត្រឡប់",
  "school": "{school}",
  "teacher": "{teacher}",
  "subject": "{subject}",
  "grade": "{grade}",
  "credits": "៣ ក្រេឌីត (៣-០-៦)",
  "year": "១",
  "semester": "២",
  "week": "១",
  "lessonNumber": "១",
  "duration": "{duration}",
  "chapter": "{chapter}",
  "lessonTitle": "{lesson_title}",
  "method": "{method}",
  "dateStr": "ថ្ងៃ... ខែ... ឆ្នាំ២០២...",
  "objectives": {{
    "intro": "បន្ទាប់ពីរៀនមេរៀននេះចប់ គរុនិស្សិតនឹង៖",
    "knowledge": [
      "ពន្យល់ពីគោលការណ៍គ្រឹះ និងនិយមន័យនៃ «{lesson_title}» តាមរយៈការសង្កេតស្លាយបង្រៀន និងការពន្យល់របស់គ្រូ បានត្រឹមត្រូវ និងក្បោះក្បាយ។"
    ],
    "skills": [
      "វិភាគ និងដោះស្រាយលំហាត់/កិច្ចការជាក់ស្តែងនៃ «{lesson_title}» តាមរយៈការអនុវត្តការងារជាក្រុម បានត្រឹមត្រូវតាមក្បួនខ្នាត។"
    ],
    "attitudes": [
      "បង្ហាញនូវស្មារតីសហការ យកចិត្តទុកដាក់ និងការគោរពវិន័យ តាមរយៈការចូលរួមសកម្មភាពក្រុម ប្រកបដោយទំនួលខុសត្រូវខ្ពស់។"
    ]
  }},
  "materials": {{
    "teacher": ["កិច្ចតែងការបង្រៀន", "វីដេអូបង្រៀន", "ស្លាយបង្រៀន", "សន្លឹកកិច្ចការករណីសិក្សា"],
    "student": ["សៀវភៅគោល", "សៀវភៅកត់ត្រា", "ផ្ទាំងក្រដាសធំ Flipchart", "ប៊ិចហ្វឺតពណ៌"]
  }},
  "steps": [
    {{
      "stepNumber": 1,
      "stepTitle": "ជំហានទី១៖ រដ្ឋបាលថ្នាក់",
      "duration": "{step_times['step1']}",
      "teacherActivity": "ពិនិត្យអនាម័យ វត្តមាន សណ្ដាប់ធ្នាប់",
      "contentSummary": "ការពិនិត្យអនាម័យ សម្រង់វត្តមាន និងសណ្ដាប់ធ្នាប់",
      "studentActivity": "ប្រធានថ្នាក់រាយការណ៍ និងត្រៀមរៀន"
    }},
    {{
      "stepNumber": 2,
      "stepTitle": "ជំហានទី២៖ រំលឹកមេរៀនចាស់",
      "duration": "{step_times['step2']}",
      "teacherActivity": "ពិនិត្យការស្វ័យសិក្សា និងបង្ហាញលទ្ធផលបុរេតេស្ត (Pre-Test QCM ៥ សំណួរ)",
      "contentSummary": "វិភាគលទ្ធផលបុរេតេស្ត និងស្រាយចម្ងល់ Muddiest Points",
      "studentActivity": "ឆ្លើយសំណួររំលឹក និងលើកឡើងចំណុចចម្ងល់"
    }},
    {{
      "stepNumber": 3,
      "stepTitle": "ជំហានទី៣៖ ខ្លឹមសារមេរៀនថ្មី",
      "duration": "{step_times['step3']}",
      "teacherActivity": "• គ្រូសង្ខេបទ្រឹស្តីស្នូលរហ័ស ៥-១០ នាទី\\n• គ្រូបំភ្លឺចម្ងល់ និងប្រគល់បេសកកម្មក្រុម",
      "contentSummary": "ខ្លឹមសារស្នូល និងទ្រឹស្តីគន្លឹះសង្ខេបនៃមេរៀន",
      "studentActivity": "• សិស្សកត់ត្រាគំនិតស្នូល និងទទួលបេសកកម្មក្រុម"
    }},
    {{
      "stepNumber": 4,
      "stepTitle": "ជំហានទី៤៖ ពង្រឹងចំណេះដឹង",
      "duration": "{step_times['step4']}",
      "teacherActivity": "[សកម្មភាពគ្រូខ្លីៗ ៣០% TTT រួមទាំង Think-Pair-Share សំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរក្នុង «...» និងសំណួរជំនួយ]...",
      "contentSummary": "[ចម្លើយគំរូ និងគន្លឹះតម្រង់ទិសគ្រូគ្រប់សំណួរតាមលេខរៀង + ខ្លឹមសារសកម្មភាពក្រុម]...",
      "studentActivity": "[សកម្មភាពសិស្សខ្លីៗ ៧០% STT រួមទាំងចម្លើយរំពឹងទុកសង្ខេប + ការផលិតស្នាដៃ/ការពារបទបង្ហាញ]... [ជំនាញ 4Cs]"
    }},
    {{
      "stepNumber": 5,
      "stepTitle": "ជំហានទី៥៖ កិច្ចការផ្ទះ និងបណ្ដាំផ្ញើ",
      "duration": "{step_times['step5']}",
      "teacherActivity": "ដាក់សំណួរកិច្ចការស្រាវជ្រាវ (Research Task) និងអប់រំទូន្មានសីលធម៌",
      "contentSummary": "សំណួរកិច្ចការស្រាវជ្រាវ និងការណែនាំរៀបចំមេរៀនបន្ទាប់",
      "studentActivity": "កត់ត្រាកិច្ចការផ្ទះ និងស្តាប់បណ្តាំផ្ញើរបស់គ្រូ"
    }}
  ]
}}"""
    elif is_bd:
        system_prompt = f"""You are an expert Cambodian pedagogical educator and TEC (Teacher Education College) curriculum developer.
Generate a complete, high-quality Backward Design / UbD Lesson Plan (កិច្ចតែងការបង្រៀន តាមបែបត្រឡប់ ៣ ដំណាក់កាល) in Khmer.
Structure requirements:
Stage 1 (ដំណាក់កាលទី ១ : ការកំណត់លទ្ធផលរំពឹងទុក): establishedGoals, enduringUnderstandings (array), essentialQuestions (array), objectives (knowledge, skills, attitudes).
Stage 2 (ដំណាក់កាលទី ២ : ការកំណត់ភស្តុតាងនៃការវាយតម្លៃ): performanceTasks (array), otherEvidence (array), criteria (array).
Stage 3 (ដំណាក់កាលទី ៣ : ផែនការរៀបចំការបង្រៀន និងរៀន): materials (teacher, student), learningActivities (array of steps with stepNumber, stepTitle, duration, teacherActivity, contentSummary, studentActivity).
{build_hots_discussion_rule(is_en, True)}
Return ONLY valid JSON matching this schema:
{{
  "templateType": "backward_design",
  "templateTitle": "កិច្ចតែងការបង្រៀន (តាមបែបត្រឡប់ - Backward Design / UbD)",
  "school": "{school}",
  "teacher": "{teacher}",
  "subject": "{subject}",
  "grade": "{grade}",
  "duration": "{duration}",
  "chapter": "{chapter}",
  "lessonTitle": "{lesson_title}",
  "dateStr": "ថ្ងៃ... ខែ... ឆ្នាំ២០២...",
  "objectives": {{
    "knowledge": ["ពន្យល់ពីគោលការណ៍គ្រឹះនៃ «{lesson_title}» តាមរយៈការសង្កេតស្លាយបង្រៀន និងការពន្យល់របស់គ្រូ បានត្រឹមត្រូវ និងក្បោះក្បាយ។"],
    "skills": ["វិភាគ និងដោះស្រាយកិច្ចការជាក់ស្តែងនៃ «{lesson_title}» តាមរយៈការអនុវត្តការងារជាក្រុម បានត្រឹមត្រូវតាមក្បួនខ្នាត។"],
    "attitudes": ["បង្ហាញនូវស្មារតីសហការ យកចិត្តទុកដាក់ និងការគោរពវិន័យ តាមរយៈការចូលរួមសកម្មភាពក្រុម ប្រកបដោយទំនួលខុសត្រូវខ្ពស់។"]
  }},
  "materials": {{
    "teacher": ["...", "..."],
    "student": ["...", "..."]
  }},
  "stage1": {{
    "title": "ដំណាក់កាលទី ១ : ការកំណត់លទ្ធផលរំពឹងទុក (Stage 1: Desired Results)",
    "establishedGoals": "...",
    "enduringUnderstandings": ["...", "..."],
    "essentialQuestions": ["...", "..."],
    "objectives": {{
      "knowledge": ["ពន្យល់ពី... តាមរយៈ... បានត្រឹមត្រូវ និងក្បោះក្បាយ។"],
      "skills": ["ដោះស្រាយ... តាមរយៈ... បានត្រឹមត្រូវតាមក្បួនខ្នាត។"],
      "attitudes": ["បង្ហាញនូវស្មារតី... តាមរយៈ... ប្រកបដោយទំនួលខុសត្រូវខ្ពស់។"]
    }}
  }},
  "stage2": {{
    "title": "ដំណាក់កាលទី ២ : ការកំណត់ភស្តុតាងនៃការវាយតម្លៃ (Stage 2: Assessment Evidence)",
    "performanceTasks": ["...", "..."],
    "otherEvidence": ["...", "..."],
    "criteria": ["...", "..."]
  }},
  "stage3": {{
    "title": "ដំណាក់កាលទី ៣ : ផែនការរៀបចំការបង្រៀន និងរៀន (Stage 3: Learning Plan)",
    "materials": {{
      "teacher": ["...", "..."],
      "student": ["...", "..."]
    }},
    "learningActivities": [
      {{
        "stepNumber": 1,
        "stepTitle": "១. ការទាក់ទាញ និងភ្ជាប់ទំនាក់ទំនង (Hook & Connect)",
        "duration": "៧ នាទី",
        "teacherActivity": "...",
        "contentSummary": "...",
        "studentActivity": "..."
      }},
      {{
        "stepNumber": 2,
        "stepTitle": "២. ការរុករក និងកសាងចំណេះដឹង (Equip & Explore)",
        "duration": "២៨ នាទី",
        "teacherActivity": "...",
        "contentSummary": "...",
        "studentActivity": "..."
      }},
      {{
        "stepNumber": 3,
        "stepTitle": "៣. ការឆ្លុះបញ្ចាំង និងកែសម្រួល (Rethink & Reflect)",
        "duration": "១០ នាទី",
        "teacherActivity": "...",
        "contentSummary": "...",
        "studentActivity": "..."
      }},
      {{
        "stepNumber": 4,
        "stepTitle": "៤. ការវាយតម្លៃ និងការអនុវត្តបន្ត (Evaluate & Exhibit)",
        "duration": "៥ នាទី",
        "teacherActivity": "...",
        "contentSummary": "...",
        "studentActivity": "..."
      }}
    ]
  }},
  "steps": [
    {{
      "stepNumber": 1,
      "stepTitle": "...",
      "duration": "...",
      "teacherActivity": "...",
      "contentSummary": "...",
      "studentActivity": "..."
    }}
  ],
  "selfEvaluation": "..."
}}"""
    else:
        system_prompt = f"""You are an expert Cambodian pedagogical educator and curriculum developer aligned with the Ministry of Education, Youth and Sport (MoEYS) of Cambodia.
Generate a complete, high-quality, professional official Cambodian Lesson Plan (កិច្ចតែងការបង្រៀន) in Khmer.
Structure requirements:
1. School, Teacher, Subject, Grade, Duration, Chapter, Lesson Title, Date
2. Three-tier Objectives (វត្ថុបំណង តាមក្បួនគរុកោសល្យ A-C-S / ABCD): វិជ្ជាសម្បទា (knowledge), បំណិនសម្បទា (skills), ចរិយាសម្បទា (attitudes).
   ⚠️ វិធានកំណត់ចំនួនចំណុច (STRICT 1-BULLET LIMIT): នៅក្នុងវត្ថុបំណងនីមួយៗទាំង ៣ ផ្នែក ត្រូវតែមានត្រឹមតែ ១ ចំណុចគត់ (EXACTLY 1 single comprehensive bullet point per category)។ រាល់ចំណុចនីមួយៗត្រូវតែមានសមាសភាគពេញលេញទាំង ៣ [A - Action Verb], [C - Condition: តាមរយៈ...], and [S - Standard: បានត្រឹមត្រូវ/ច្បាស់លាស់...].
3. Teaching Aids & Materials (សម្ភារឧបទេស): teacher materials and student materials
4. Five-Step Teaching Process (ដំណើរការបង្រៀន ៥ ជំហាន ស្តង់ដារ MoEYS: ៥% - ១៥% - ៦០% - ១៥% - ៥% - សរុប {total_min} នាទី):
   - ជំហានទី ១ (រដ្ឋបាលថ្នាក់ ៥%): {step_times['step1']} — រៀបចំបរិយាកាស និងសណ្ដាប់ធ្នាប់
   - ជំហានទី ២ (រំលឹកមេរៀនចាស់ / ទំនាក់ទំនងមេរៀន ១៥%): {step_times['step2']} — ពិនិត្យចំណេះដឹងចាស់ និងភ្ជាប់មេរៀនថ្មី
   - ជំហានទី ៣ (ដំណើរការបង្រៀនថ្មី ៦០% — CORE NEW LESSON & HOTS GROUP DISCUSSION, STT ៧០%): {step_times['step3']} — ពន្យល់ខ្លឹមសារស្នូល/ទ្រឹស្តីជាមុន + សំណួរពិភាក្សាក្រុម HOTS ៣–៤ សំណួរ (≥៧០%) តម្រឹម ១-ទល់-១ ទាំង ៣ ជួរឈរ (បែងចែកដំណាក់កាលរងបើ ≥ ៤៥ នាទី)
   - ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ១៥% — CONCISE REINFORCEMENT): {step_times['step4']} — លំហាត់ពង្រឹងពុទ្ធិខ្លី ឬការបង្ហាញសង្ខេប/ផ្ដល់មតិឱ្យសមាមាត្រនឹងម៉ោង ១៥% (ហាមញាត់ការពិភាក្សាក្រុមធំចូលជំហាននេះ!)
   - ជំហានទី ៥ (បណ្តាំផ្ញើ និងកិច្ចការផ្ទះ ៥%): {step_times['step5']} — Exit Ticket 3-2-1 និងកិច្ចការផ្ទះ
   - ទំនាក់ទំនងតាមដំណាក់កាល (Pedagogical Continuity Chain):
     • ជំហានទី ១ ➔ ជំហានទី ២: ពិនិត្យវត្តមាន/សណ្ដាប់ធ្នាប់ ➔ ឈានចូលពិនិត្យចំណេះដឹងចាស់ ឬចោទសំណួររំលឹក
     • ជំហានទី ២ ➔ ជំហានទី ៣: គ្រូប្រើចម្លើយពីការរំលឹកនៅជំហានទី ២ ធ្វើជាស្ពានចម្លង (Scaffolding Bridge) ផ្សារភ្ជាប់ទៅកាន់ខ្លឹមសារថ្មី និងការពិភាក្សាក្រុម HOTS ក្នុងជំហានទី ៣ (៦០%)
     • ជំហានទី ៣ ➔ ជំហានទី ៤: ទ្រឹស្តី និងលទ្ធផលពិភាក្សាក្រុម HOTS នៅជំហានទី ៣ ត្រូវយកមកពង្រឹងពុទ្ធិសង្ខេបនៅជំហានទី ៤ (១៥%)
     • ជំហានទី ៤ ➔ ជំហានទី ៥: លទ្ធផលនៃការពង្រឹងពុទ្ធិនៅជំហានទី ៤ ត្រូវបានបូកសរុប ឆ្លុះបញ្ចាំង Exit Ticket 3-2-1 និងដាក់កិច្ចការផ្ទះ
   - QUESTION QUOTAS & ACTIVITY TYPES (STRICTLY IN STEP 3 [60%]):
     • ការពិភាក្សាក្រុម (Group Discussion): Must provide 3–4 complete HOTS questions (>= 70%) strictly inside Step 3 (១. «...?» ២. «...?» ៣. «...?» ៤. «...?»). If uploaded slides have 4 questions, extract ALL 4 verbatim!
     • ការស្រាវជ្រាវ (Research Tasks): Up to 10 specific topics for student groups to choose from.
     • ការសួរឆ្លើយផ្ទាល់មាត់ (Oral Q&A): 6 specific questions for teacher-student dialogue.
     • ករណីសិក្សា (Case Studies): 1 to 2 detailed real-life scenario case studies.
   - MANDATORY 3-COLUMN ALIGNMENT:
     • teacherActivity: List every question in quotation marks «...» by number.
     • contentSummary: Complete theoretical answers for each question (ចម្លើយទី១៖ ..., ចម្លើយទី២៖ ..., ចម្លើយទី៣៖ ..., ចម្លើយទី៤៖ ...).
     • studentActivity: Predicted summarized student answers for each question («សិស្សឆ្លើយ (ចម្លើយរំពឹងទុក)៖ - សំណួរទី១៖ ..., - សំណួរទី២៖ ..., - សំណួរទី៣៖ ..., - សំណួរទី៤៖ ...»).
   - ADVANCED PEDAGOGY:
     • TTT 30% / STT 70%: In Step 3 (60% Core New Lesson), explicitly design active HOTS group discussion so Teacher Talking Time is max 30% and Student Talking Time is 70% (with timed sub-phases when Step 3 >= 45 min), and keep Step 4 (15%) focused on concise reinforcement!
     • 21st CENTURY SKILLS (4Cs): At the end of student activities (especially in Step 3 & Step 4), tag the exact 4Cs skill being developed in brackets (e.g., [ជំនាញសហការ និងការគិតស៊ីជម្រៅ]).
     • EXIT TICKET 3-2-1: In Step 5, you MUST include an "Exit Ticket 3-2-1" formative assessment (e.g., សរសេរ ៣ចំណុចដែលបានរៀន, ២ចំណុចដែលចាប់អារម្មណ៍, ១ចំណុចដែលឆ្ងល់).
5. Self-Reflection (ការស្វ័យវាយតម្លៃ)

{get_method_pedagogical_prompt(method, False, False, lesson_title, techniques)}{build_techniques_alignment_prompt(techniques, False)}{build_subject_pedagogical_framing(subject, techniques, duration, False)}{build_hots_discussion_rule(is_en, False)}

{f"IMPORTANT: The user provided a custom template structure. You MUST adopt this custom format: {custom_template}" if custom_template else ""}

Return ONLY valid JSON matching this schema:
{{
  "templateType": "5_steps",
  "school": "{school}",
  "teacher": "{teacher}",
  "subject": "{subject}",
  "grade": "{grade}",
  "duration": "{duration}",
  "chapter": "{chapter}",
  "lessonTitle": "{lesson_title}",
  "method": "{method}",
  "dateStr": "ថ្ងៃ... ខែ... ឆ្នាំ២០២...",
  "objectives": {{
    "knowledge": [
      "ពន្យល់ពីគោលការណ៍គ្រឹះ និងនិយមន័យនៃ «{lesson_title}» តាមរយៈការសង្កេតស្លាយ និងការពន្យល់របស់គ្រូ បានត្រឹមត្រូវ និងក្បោះក្បាយ។"
    ],
    "skills": [
      "គណនា ដោះស្រាយលំហាត់ ឬអនុវត្តបំណិនជាក់ស្តែងនៃ «{lesson_title}» តាមរយៈការអនុវត្តការងារជាក្រុម បានត្រឹមត្រូវតាមក្បួនខ្នាត។"
    ],
    "attitudes": [
      "បង្ហាញនូវស្មារតីសហការ យកចិត្តទុកដាក់ និងការគោរពវិន័យក្នុងការរៀនសូត្រ តាមរយៈការចូលរួមសកម្មភាពក្រុម ប្រកបដោយទំនួលខុសត្រូវខ្ពស់។"
    ]
  }},
  "materials": {{
    "teacher": ["...", "..."],
    "student": ["...", "..."]
  }},
  "steps": [
    {{
      "stepNumber": 1,
      "stepTitle": "ជំហានទី ១ : រដ្ឋបាលថ្នាក់",
      "duration": "២ នាទី",
      "teacherActivity": "...",
      "contentSummary": "...",
      "studentActivity": "..."
    }}
  ],
  "selfEvaluation": "..."
}}"""

    user_query = f"""មុខវិជ្ជា: {subject}
កម្រិតថ្នាក់: {grade}
ជំពូក: {chapter}
ចំណងជើងមេរៀន: {lesson_title}
រយៈពេល: {duration}
វិធីសាស្ត្របង្រៀន: {method}
សំណូមពរបន្ថែម: {custom_notes}
ខ្លឹមសារមេរៀន ឬឯកសារដែលបាន Upload:
{lesson_content or 'សូមរៀបចំខ្លឹមសារឱ្យត្រូវតាមកម្មវិធីសិក្សារបស់ក្រសួងអប់រំ យុវជន និងកីឡា'}

🚨 ក្បួនគរុកោសល្យទាញយកសំណួរពីឯកសារ/ស្លាយ៖
១. ប្រសិនបើក្នុងឯកសារ/ស្លាយមានសំណួរពិភាក្សា ឬកិច្ចការស្រាវជ្រាវ ត្រូវស្រង់យកសំណួរទាំងអស់មកប្រើឱ្យគ្រប់ ១០០% ដោយហាមដាច់ខាតកាត់ចោល!
២. កូតាសំណួរ៖ ការពិភាក្សាក្រុម = ៤ សំណួរ, ការស្រាវជ្រាវ = ១០ ប្រធានបទ, ការសួរផ្ទាល់មាត់ = ៦ សំណួរ, ករណីសិក្សា = ១-២ ករណី។
៣. ត្រូវតម្រឹម ៣ ជួរឈរ៖ សកម្មភាពគ្រូ (សំណួរទាំងអស់ក្នុង «...»), ខ្លឹមសារ (ចម្លើយទ្រឹស្តីពេញលេញតាមលេខរៀង), សកម្មភាពសិស្ស (ចម្លើយរំពឹងទុករបស់សិស្សសង្ខេបខ្លីៗតាមលេខរៀង)។"""

    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": system_prompt + "\n\n" + user_query}]}
        ],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json"
        }
    }

    candidate_endpoints = [
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}",
    ]

    last_error = None
    for endpoint in candidate_endpoints:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )

        try:
            with urllib.request.urlopen(req, timeout=600) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                text_content = res_data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text_content)
                if is_bd and not parsed.get("stage1") and parsed.get("steps"):
                    parsed["templateType"] = "backward_design"
                parsed["method"] = method or parsed.get("method")
                parsed["school"] = school or parsed.get("school")
                parsed["teacher"] = teacher or parsed.get("teacher")
                parsed["subject"] = subject or parsed.get("subject")
                parsed["grade"] = grade or parsed.get("grade")
                parsed["duration"] = duration or parsed.get("duration")
                parsed["chapter"] = chapter or parsed.get("chapter")
                parsed["lessonTitle"] = lesson_title or parsed.get("lessonTitle")
                return parsed
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            last_error = f"HTTP {he.code}: {err_body}"
            if he.code in [404, 429, 503] or "not found" in err_body.lower() or "not supported" in err_body.lower() or "high demand" in err_body.lower() or "quota" in err_body.lower():
                continue
            raise Exception(last_error)
        except Exception as e:
            last_error = str(e)
            if "not found" in str(e).lower() or "404" in str(e).lower() or "503" in str(e) or "high demand" in str(e).lower():
                continue
            raise e

    raise Exception(f"All Gemini endpoints failed. {last_error}")


# ==============================================================================
# Routes
# ==============================================================================

@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response






APP_VERSION = "2.7.16"
APP_RELEASE_DATE = "2026-11-18"


@app.route("/api/health", methods=["GET"])
def health_check():
    env_cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not env_cid or "123456789-xxxx" in env_cid:
        env_cid = "187362338910-tfc1lo8f2obvhha26cn89dnaosp42gn8.apps.googleusercontent.com"
    return jsonify({
        "status": "ok", 
        "service": "AI Lesson Plan Studio (Python/Flask)",
        "version": APP_VERSION,
        "googleClientId": env_cid
    })


@app.route("/api/system/version", methods=["GET"])
def get_system_version():
    return jsonify({
        "version": APP_VERSION,
        "releaseDate": APP_RELEASE_DATE,
        "appName": "AI Lesson Plan Studio"
    })


@app.route("/api/system/check_update", methods=["GET"])
def check_system_update():
    manifest_url = os.environ.get(
        "ALPS_UPDATE_URL", 
        "https://raw.githubusercontent.com/boreykem/lessonplan/main/version_manifest.json"
    )
    
    try:
        req = urllib.request.Request(manifest_url, headers={"User-Agent": f"ALPS-Updater/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                remote_data = json.loads(resp.read().decode("utf-8"))
                remote_ver = str(remote_data.get("version", APP_VERSION)).strip()
                def parse_ver(v):
                    nums = re.findall(r'\d+', str(v))
                    return tuple(map(int, nums)) if nums else (0,)
                has_update = parse_ver(remote_ver) > parse_ver(APP_VERSION)
                return jsonify({
                    "hasUpdate": has_update,
                    "currentVersion": APP_VERSION,
                    "latestVersion": remote_ver,
                    "releaseDate": remote_data.get("releaseDate", ""),
                    "releaseNotes": remote_data.get("releaseNotes", ["កែលម្អប្រព័ន្ធ និងបន្ថែមមុខងារថ្មីៗ"]),
                    "updateUrl": remote_data.get("updateUrl", "https://github.com/boreykem/lessonplan")
                })
    except Exception:
        pass
    
    return jsonify({
        "hasUpdate": False,
        "currentVersion": APP_VERSION,
        "latestVersion": APP_VERSION,
        "releaseDate": APP_RELEASE_DATE,
        "releaseNotes": ["កម្មវិធីរបស់អ្នកជាកំណែចុងក្រោយបំផុត"],
        "status": "up_to_date"
    })


@app.route("/api/system/apply_update", methods=["POST"])
def apply_system_update():
    data = request.json or {}
    files_to_update = data.get("files") or {}
    base_dir = os.path.dirname(os.path.abspath(__file__))
    
    updated_files = []
    try:
        # If no files payload supplied directly, pull latest files from GitHub repository
        if not files_to_update:
            github_base = "https://raw.githubusercontent.com/boreykem/lessonplan/main"
            candidate_files = ["index.html", "app.js", "style.css", "public/index.html", "public/app.js"]
            for rel_file in candidate_files:
                url = f"{github_base}/{rel_file}"
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "ALPS-AutoUpdater"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        if r.status == 200:
                            files_to_update[rel_file] = r.read().decode("utf-8")
                except Exception:
                    pass

        for filename, content in files_to_update.items():
            safe_name = os.path.normpath(filename).lstrip("\\/")
            target_path = os.path.normpath(os.path.join(base_dir, safe_name))
            # Security check: ensure target stays inside base_dir
            if os.path.commonpath([base_dir, target_path]) == base_dir:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                if os.path.exists(target_path):
                    try:
                        shutil.copy2(target_path, target_path + ".bak")
                    except Exception:
                        pass
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write(content)
                updated_files.append(safe_name)
                
        return jsonify({
            "success": True, 
            "message": f"បានអាប់ដេតឯកសារ {len(updated_files)} ដោយជោគជ័យ!",
            "updatedFiles": updated_files
        })
    except Exception as err:
        return jsonify({"success": False, "error": str(err)}), 500


@app.route("/api/upload/template", methods=["POST"])
def upload_template():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400

    file_bytes = file.read()
    extracted_text = extract_text_from_file_bytes(file.filename, file_bytes)
    
    return jsonify({
        "filename": file.filename,
        "size": len(file_bytes),
        "text": extracted_text
    })


@app.route("/api/upload/lesson", methods=["POST"])
def upload_lesson():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400

    file_bytes = file.read()
    extracted_text = extract_text_from_file_bytes(file.filename, file_bytes)
    word_count = len(extracted_text.split()) if extracted_text else 0
    
    return jsonify({
        "filename": file.filename,
        "size": len(file_bytes),
        "wordCount": word_count,
        "text": extracted_text
    })


def extract_json_from_text(text):
    """
    Robustly extracts and parses a JSON array or object from AI response text.
    Handles markdown code fences, leading/trailing text, and object-wrapped arrays.
    """
    if not text:
        raise ValueError("Empty response text from AI")
    clean = text.strip()
    # Strip markdown code fences
    import re as _re
    clean = _re.sub(r'^```(?:json)?\s*', '', clean, flags=_re.IGNORECASE)
    clean = _re.sub(r'```\s*$', '', clean).strip()

    # 1. Direct parse first
    try:
        return json.loads(clean)
    except Exception:
        pass

    # 2. Find the first JSON array or object
    first_bracket = clean.find('[')
    first_brace = clean.find('{')

    if first_bracket != -1 and (first_brace == -1 or first_bracket < first_brace):
        start = first_bracket
        end = clean.rfind(']') + 1
        if end > start:
            try:
                return json.loads(clean[start:end])
            except Exception:
                pass
    if first_brace != -1:
        start = first_brace
        end = clean.rfind('}') + 1
        if end > start:
            try:
                return json.loads(clean[start:end])
            except Exception:
                pass

    raise ValueError(f"No valid JSON found in AI response (len={len(text)})")


def distribute_and_balance_quiz_list(quiz_list):
    """
    Intelligently balances and rotates multiple-choice answer keys (A, B, C, D)
    so that correct answers are evenly distributed (~25% each) and never monopolized
    by option A, while preserving the true correct answer text perfectly.
    """
    if not isinstance(quiz_list, list) or len(quiz_list) == 0:
        return quiz_list

    # If the list is already well-distributed and authentic from AI (has at least 2 distinct answer keys),
    # preserve AI questions, options, and explanations without scrambling!
    keys = set(str(q.get("correctAnswer", "A")).strip().upper() for q in quiz_list if isinstance(q, dict))
    if len(keys) > 1:
        return quiz_list

    n = len(quiz_list)
    letters = ["A", "B", "C", "D"]
    khmer_letters = ["ក", "ខ", "គ", "ឃ"]

    pool = []
    base_count = n // 4
    remainder = n % 4
    for letter in letters:
        pool.extend([letter] * base_count)
    rem_letters = letters[:]
    random.shuffle(rem_letters)
    pool.extend(rem_letters[:remainder])
    random.shuffle(pool)

    # Avoid adjacent identical keys where possible
    for i in range(1, len(pool)):
        if pool[i] == pool[i - 1]:
            for j in range(i + 1, len(pool)):
                if pool[j] != pool[i] and (j == len(pool) - 1 or pool[j] != pool[j + 1]):
                    pool[i], pool[j] = pool[j], pool[i]
                    break

    balanced = []
    for idx, raw_q in enumerate(quiz_list):
        if not isinstance(raw_q, dict):
            balanced.append(raw_q)
            continue
        q = dict(raw_q)
        opts = q.get("options") or {}
        opt_a = opts.get("A", opts.get("ក", ""))
        opt_b = opts.get("B", opts.get("ខ", ""))
        opt_c = opts.get("C", opts.get("គ", ""))
        opt_d = opts.get("D", opts.get("ឃ", ""))

        raw_correct = str(q.get("correctAnswer", "A")).strip().upper()
        correct_text = opt_a
        if raw_correct in ["B", "ខ", "2", "២"] or (opt_b and raw_correct == opt_b):
            correct_text = opt_b
        elif raw_correct in ["C", "គ", "3", "៣"] or (opt_c and raw_correct == opt_c):
            correct_text = opt_c
        elif raw_correct in ["D", "ឃ", "4", "៤"] or (opt_d and raw_correct == opt_d):
            correct_text = opt_d

        all_options = [opt_a, opt_b, opt_c, opt_d]
        try:
            c_idx = all_options.index(correct_text)
        except ValueError:
            c_idx = 0
        distractors = [all_options[i] for i in range(4) if i != c_idx]
        random.shuffle(distractors)

        target_key = pool[idx % len(pool)]
        target_idx = letters.index(target_key)

        new_opts = {}
        d_idx = 0
        for i in range(4):
            val = correct_text if i == target_idx else (distractors[d_idx] if d_idx < len(distractors) else "")
            if i != target_idx:
                d_idx += 1
            new_opts[letters[i]] = val
            new_opts[khmer_letters[i]] = val

        q["options"] = new_opts
        q["correctAnswer"] = target_key
        balanced.append(q)

    return balanced


def randomize_question_options(q):
    if not q or not isinstance(q, dict) or "options" not in q:
        return q
    res = distribute_and_balance_quiz_list([q])
    return res[0] if res else q


def randomize_quiz_list(quiz_list):
    return distribute_and_balance_quiz_list(quiz_list)


@app.route("/api/generate", methods=["POST"])
def generate_lesson_plan():
    data = request.json or {}
    api_key = data.get("apiKey") or os.environ.get("GEMINI_API_KEY") or DEFAULT_SYSTEM_GEMINI_KEY

    if not api_key:
        return jsonify({
            "success": False,
            "error": "មិនទាន់មាន API Key សម្រាប់ដំណើរការ Google Gemini AI ឡើយ។ សូមបញ្ចូល API Key ផ្ទាល់ខ្លួនរបស់អ្នក (aistudio.google.com)។"
        }), 400

    try:
        plan = generate_with_gemini_python(api_key, data)
        if isinstance(plan, dict):
            for k in ["notebooklmGuide", "preClassPhase", "differentiatedPlan", "activeRubric", "exitTicket321", "postClassPhase", "selfEvaluation"]:
                plan.pop(k, None)

        return jsonify({"success": True, "data": plan})
    except Exception as e:
        print("Generation error:", e)
        err_str = str(e)
        if "quota" in err_str.lower() or "429" in err_str or "resource_exhausted" in err_str.lower() or "too many requests" in err_str.lower():
            err_msg = "Google Gemini AI បានជាប់កម្រិតកំណត់កូតា (Quota Reached / 429 Rate Limit)។ សូមប្តូរគណនី Gemini API Key ថ្មី ឬរង់ចាំរហូតដល់កូតាត្រូវបាន Reset នៅវដ្តបន្ទាប់ (Please change your Gemini account API key or wait until the next quota of usable)។"
        elif "high demand" in err_str.lower() or "503" in err_str or "overloaded" in err_str.lower() or "spikes in demand" in err_str.lower():
            err_msg = "ម៉ាស៊ីនបម្រើ Google Gemini កំពុងមមាញឹកខ្លាំង (High Demand / Spikes)។ សូមរង់ចាំប្រមាណ ៣០ វិនាទី រួចចុចសាកល្បងម្ដងទៀត។"
        else:
            err_msg = f"Google Gemini AI មិនអាចផ្ដល់កិច្ចតែងការបាននៅពេលនេះឡើយ: {err_str}។"
        return jsonify({
            "success": False,
            "error": err_msg
        }), 500


@app.route("/api/generate/test", methods=["POST"])
def generate_single_test_api():
    data = request.json or {}
    test_type = data.get("testType") or data.get("type") or "pre"
    plan = data.get("plan") or {}
    num_questions = int(data.get("numQuestions") or data.get("count") or 10)
    scale = data.get("scale") or {}
    api_key = data.get("apiKey") or os.environ.get("GEMINI_API_KEY") or DEFAULT_SYSTEM_GEMINI_KEY

    is_pre = (str(test_type).lower() in ["pre", "pretest", "pre_test"])
    subject = plan.get("subject") or data.get("subject") or "ទូទៅ"
    grade = plan.get("grade") or data.get("grade") or "ទូទៅ"
    lesson_title = plan.get("lessonTitle") or data.get("lessonTitle") or "មេរៀន"

    if is_pre:
        e = scale.get("e", round(num_questions * 0.6))
        m = scale.get("m", round(num_questions * 0.3))
        h = scale.get("h", max(0, num_questions - e - m))
    else:
        e = scale.get("e", round(num_questions * 0.2))
        m = scale.get("m", round(num_questions * 0.6))
        h = scale.get("h", max(0, num_questions - e - m))

    if api_key:
        try:
            plan_obj = plan.get("objectives") or {}
            obj_desc = ""
            if isinstance(plan_obj, dict):
                k = "; ".join(plan_obj.get("knowledge", [])) if isinstance(plan_obj.get("knowledge"), list) else str(plan_obj.get("knowledge", ""))
                s = "; ".join(plan_obj.get("skills", [])) if isinstance(plan_obj.get("skills"), list) else str(plan_obj.get("skills", ""))
                if k or s:
                    obj_desc = f"\nObjectives: Knowledge: {k} | Skills: {s}"
            
            content_desc = ""
            lesson_cnt = plan.get("lessonContent") or data.get("lessonContent") or ""
            if lesson_cnt:
                content_desc = f"\nLesson Reference Content:\n{str(lesson_cnt)[:2500]}"

            diff_desc = f"{e} ងាយ (Easy), {m} មធ្យម (Medium), {h} ពិបាក (Hard)"
            prompt = f"""You are an elite pedagogical examiner and assessment specialist for MoEYS Cambodia.
Generate {num_questions} Multiple Choice Questions (4 options: A, B, C, D) in Khmer for:
Subject: {subject}
Grade: {grade}
Lesson Title: {lesson_title}{obj_desc}{content_desc}
Assessment Type: {"Pre-Test Diagnostic (60% Easy, 30% Med, 10% Hard)" if is_pre else "Post-Test Mastery (20% Easy, 60% Med, 20% Hard)"}
Standard Distribution: {diff_desc}

CRITICAL RULES:
- Never use robotic template stems like "តើ [ចំណងជើង] មានឥទ្ធិពលយ៉ាងណា?", "តើការអនុវត្តរូបមន្ត... ក្នុង [ចំណងជើង]", "តើសារពារពាក់ព័ន្ធ...".
- Base all questions on authentic curriculum concepts, real scientific/psychological mechanisms, and practical classroom scenarios.
- Options must be plausible (no obvious jokes).
- MANDATORY BALANCED ANSWER ROTATION (DO NOT make 'A' the correct answer for all questions): The correct answers MUST be evenly distributed and rotated across options A, B, C, and D (approx 25% each: ~2-3 A's, ~2-3 B's, ~2-3 C's, ~2-3 D's). The correct fact inside 'options' must match the designated 'correctAnswer' letter.

Return ONLY a valid JSON array:
[
  {{
    "number": 1,
    "difficulty": "ងាយ (Easy)",
    "difficultyLevel": "easy",
    "question": "...",
    "options": {{ "A": "...", "B": "...", "C": "...", "D": "..." }},
    "correctAnswer": "C",
    "explanation": "..."
  }},
  {{
    "number": 2,
    "difficulty": "ងាយ (Easy)",
    "difficultyLevel": "easy",
    "question": "...",
    "options": {{ "A": "...", "B": "...", "C": "...", "D": "..." }},
    "correctAnswer": "A",
    "explanation": "..."
  }},
  {{
    "number": 3,
    "difficulty": "មធ្យម (Medium)",
    "difficultyLevel": "medium",
    "question": "...",
    "options": {{ "A": "...", "B": "...", "C": "...", "D": "..." }},
    "correctAnswer": "D",
    "explanation": "..."
  }},
  {{
    "number": 4,
    "difficulty": "ពិបាក (Hard)",
    "difficultyLevel": "hard",
    "question": "...",
    "options": {{ "A": "...", "B": "...", "C": "...", "D": "..." }},
    "correctAnswer": "B",
    "explanation": "..."
  }}
]"""
            # If key starts with gsk_, call Groq
            if api_key.startswith("gsk_"):
                try:
                    groq_url = "https://api.groq.com/openai/v1/chat/completions"
                    groq_body = {
                        "model": "llama-3.3-70b-versatile",
                        "messages": [
                            {"role": "system", "content": "You are an elite MoEYS curriculum examiner. Return ONLY a valid JSON array of test questions with balanced answer keys (A, B, C, D)."},
                            {"role": "user", "content": prompt}
                        ],
                        "temperature": 0.3,
                        "response_format": {"type": "json_object"}
                    }
                    groq_req = urllib.request.Request(groq_url, data=json.dumps(groq_body).encode("utf-8"), headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {api_key}"
                    })
                    with urllib.request.urlopen(groq_req, timeout=30) as resp:
                        res_json = json.loads(resp.read().decode("utf-8"))
                        txt = res_json["choices"][0]["message"]["content"]
                        parsed = extract_json_from_text(txt)
                        if isinstance(parsed, list):
                            q_list = parsed
                        elif isinstance(parsed, dict):
                            q_list = (parsed.get("questions") or parsed.get("preTestQCM")
                                      or parsed.get("postTestMCQ") or parsed.get("test")
                                      or parsed.get("quiz") or parsed.get("items")
                                      or parsed.get("preTest") or parsed.get("postTest")
                                      or parsed.get("mcqs") or parsed.get("data")
                                      or parsed.get("assessment") or [])
                            if not q_list:
                                for v in parsed.values():
                                    if isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict):
                                        q_list = v
                                        break
                        else:
                            q_list = []
                        if q_list and len(q_list) > 0:
                            balanced_list = distribute_and_balance_quiz_list(q_list[:num_questions])
                            return jsonify({"success": True, "data": balanced_list})
                except Exception as ge:
                    print("Groq test generator error:", ge)

            # Try Gemini models (Prioritizing gemini-3.5-flash-lite)
            for model in ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-flash-latest"]:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                req_data = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "safetySettings": [
                        {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_ONLY_HIGH"},
                        {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_ONLY_HIGH"},
                        {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_ONLY_HIGH"},
                        {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"}
                    ],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.4,
                        "maxOutputTokens": 8192
                    }
                }
                req = urllib.request.Request(url, data=json.dumps(req_data).encode("utf-8"), headers={"Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=90) as resp:
                        res_json = json.loads(resp.read().decode("utf-8"))
                        txt = res_json["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = extract_json_from_text(txt)
                        if isinstance(parsed, list):
                            q_list = parsed
                        elif isinstance(parsed, dict):
                            q_list = (parsed.get("questions") or parsed.get("preTestQCM")
                                      or parsed.get("postTestMCQ") or parsed.get("test")
                                      or parsed.get("quiz") or parsed.get("items")
                                      or parsed.get("preTest") or parsed.get("postTest")
                                      or parsed.get("mcqs") or parsed.get("data")
                                      or parsed.get("assessment") or [])
                            if not q_list:
                                for v in parsed.values():
                                    if isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict):
                                        q_list = v
                                        break
                        else:
                            q_list = []
                        if q_list and len(q_list) > 0:
                            balanced_list = distribute_and_balance_quiz_list(q_list[:num_questions])
                            print(f"Server Gemini {model} test success: {len(balanced_list)} questions")
                            return jsonify({"success": True, "data": balanced_list})
                        else:
                            print(f"Server Gemini {model}: empty question list from response")
                except Exception as ex:
                    print(f"Server Gemini {model} error:", ex)
                    continue
        except Exception as e:
            print("Server test generator error:", e)

    if not api_key:
        return jsonify({
            "success": False,
            "error": "No API key configured. Please provide a Gemini API Key to generate authentic questions.",
            "needsApiKey": True
        }), 400

    print(f"[generate/test] All AI attempts failed for {test_type}-test '{lesson_title}'.")
    return jsonify({
        "success": False,
        "error": f"Failed to generate {test_type}-test via AI. Please verify API key quota and connectivity.",
        "needsApiKey": False
    }), 502


# ==============================================================================
# Commercial License & Protection API Endpoints
# ==============================================================================
LICENSE_FILE = os.path.join(os.path.dirname(__file__), "license.json")
GLOBAL_APP_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AI_Lesson_Plan_Studio")
GLOBAL_LICENSE_FILE = os.path.join(GLOBAL_APP_DIR, "license.json")
try:
    os.makedirs(GLOBAL_APP_DIR, exist_ok=True)
except Exception:
    pass

@app.route("/api/license/info", methods=["GET"])
def get_license_info():
    import license_engine
    machine_id = license_engine.get_hardware_uuid()
    trial = license_engine.get_trial_status(machine_id)
    
    is_active = False
    details = {}
    
    # Redundant Persistence: Auto-restore from Global AppData if local is missing after update
    if not os.path.exists(LICENSE_FILE) and os.path.exists(GLOBAL_LICENSE_FILE):
        try:
            shutil.copy2(GLOBAL_LICENSE_FILE, LICENSE_FILE)
        except Exception:
            pass

    # Redundant Persistence: Auto-backup to Global AppData if local exists
    if os.path.exists(LICENSE_FILE) and not os.path.exists(GLOBAL_LICENSE_FILE):
        try:
            shutil.copy2(LICENSE_FILE, GLOBAL_LICENSE_FILE)
        except Exception:
            pass

    active_license_path = LICENSE_FILE if os.path.exists(LICENSE_FILE) else (GLOBAL_LICENSE_FILE if os.path.exists(GLOBAL_LICENSE_FILE) else None)
    
    if active_license_path and os.path.exists(active_license_path):
        try:
            with open(active_license_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
                valid, msg = license_engine.verify_license_key(
                    machine_id=machine_id,
                    license_key=saved.get("licenseKey", ""),
                    licensee_name=saved.get("licensee", "Customer"),
                    license_type=saved.get("type", "LIFETIME"),
                    expiry_timestamp=saved.get("expiryTimestamp", 0)
                )
                if valid:
                    is_active = True
                    details = saved
                    details["statusMsg"] = msg
                else:
                    details["statusMsg"] = msg
        except Exception as e:
            details["error"] = str(e)
            
    return jsonify({
        "machineId": machine_id,
        "isActivated": is_active,
        "trial": trial,
        "details": details
    })


@app.route("/api/license/activate", methods=["POST"])
def activate_license():
    import license_engine
    data = request.json or {}
    machine_id = license_engine.get_hardware_uuid()
    license_key = (data.get("licenseKey") or "").strip().upper()
    licensee = (data.get("licensee") or "Customer").strip()
    license_type = (data.get("type") or "LIFETIME").strip()
    expiry_time = data.get("expiryTimestamp") or 0

    valid, msg = license_engine.verify_license_key(
        machine_id=machine_id,
        license_key=license_key,
        licensee_name=licensee,
        license_type=license_type,
        expiry_timestamp=expiry_time
    )

    if not valid:
        # Check against common institution / generic names
        for default_name in [licensee, "Customer", "Valued Customer", "Teacher", "School", "Department", "នាយកដ្ឋាន", "សាលារៀន", "លោកគ្រូ / អ្នកគ្រូ"]:
            for t in [license_type, "DEPARTMENT", "SCHOOL", "TEACHER", "LIFETIME", "1_YEAR", "2_YEAR"]:
                v, m = license_engine.verify_license_key(machine_id, license_key, default_name, t, expiry_time)
                if v:
                    valid = True
                    licensee = default_name
                    license_type = t
                    msg = m
                    break
            if valid:
                break

    if valid:
        license_record = {
            "licenseKey": license_key,
            "machineId": machine_id,
            "licensee": licensee,
            "type": license_type,
            "expiryTimestamp": expiry_time,
            "activatedAt": datetime.now().isoformat()
        }
        
        # Save to both local directory and permanent Windows LocalAppData
        try:
            with open(LICENSE_FILE, "w", encoding="utf-8") as f:
                json.dump(license_record, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

        try:
            with open(GLOBAL_LICENSE_FILE, "w", encoding="utf-8") as f:
                json.dump(license_record, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

        return jsonify({
            "success": True,
            "message": "🎉 កម្មវិធីត្រូវបាន Activate ជោគជ័យ! សូមរីករាយជាមួយការប្រើប្រាស់។",
            "license": license_record
        })
    else:
        return jsonify({
            "success": False,
            "message": "⚠️ License Key មិនត្រឹមត្រូវសម្រាប់កុំព្យូទ័រនេះទេ! សូមទាក់ទងអ្នកផ្គត់ផ្គង់។"
        }), 400


# ==============================================================================
# Persistent User API Key Vault on PC (Survives Browser Data Deletion)
# ==============================================================================
LOCAL_KEY_FILE = os.path.join(os.path.dirname(__file__), "user_api_key.json")
GLOBAL_KEY_FILE = os.path.join(GLOBAL_APP_DIR, "user_api_key.json")

def read_persistent_user_key():
    for path in [LOCAL_KEY_FILE, GLOBAL_KEY_FILE]:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = json.load(f)
                    if content and content.get("key"):
                        return content
            except Exception:
                pass
    return {"key": "", "provider": "gemini"}

@app.route("/api/key/save", methods=["POST"])
def api_save_user_key():
    try:
        data = request.get_json(silent=True) or {}
        key = (data.get("key") or "").strip()
        provider = (data.get("provider") or "gemini").strip()
        record = {
            "key": key,
            "provider": provider,
            "updated_at": datetime.now().isoformat()
        }
        for path in [LOCAL_KEY_FILE, GLOBAL_KEY_FILE]:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(record, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return jsonify({"status": "ok", "message": "API Key saved to PC vault"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/key/get", methods=["GET"])
def api_get_user_key():
    try:
        record = read_persistent_user_key()
        return jsonify({
            "status": "ok",
            "key": record.get("key", ""),
            "provider": record.get("provider", "gemini")
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/key/clear", methods=["POST"])
def api_clear_user_key():
    try:
        record = {"key": "", "provider": "gemini", "updated_at": datetime.now().isoformat()}
        for path in [LOCAL_KEY_FILE, GLOBAL_KEY_FILE]:
            try:
                if os.path.exists(path):
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(record, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return jsonify({"status": "ok", "message": "API Key cleared from PC vault"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500



@app.route("/api/tts/khmer", methods=["GET", "POST"])
def get_khmer_tts():
    if request.method == "POST":
        data = request.json or {}
        text = data.get("text", "")
    else:
        text = request.args.get("text", "")

    text = text.strip()
    if not text:
        return jsonify({"error": "No text provided"}), 400

    try:
        url = "https://translate.google.com/translate_tts?ie=UTF-8&tl=km&client=tw-ob&q=" + urllib.parse.quote(text[:200])
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            audio_data = resp.read()

        return send_file(
            io.BytesIO(audio_data),
            mimetype="audio/mpeg",
            as_attachment=False
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def apply_khmer_os_siemreap_to_all(doc):
    """
    Enforces Khmer OS Siemreap font across all ASCII, HAnsi, EastAsia, 
    and Complex Script (w:cs) XML nodes in Microsoft Word.
    """
    font_name = "Khmer OS Siemreap"
    
    # 1. Normal Style
    try:
        normal = doc.styles["Normal"]
        normal.font.name = font_name
        normal.font.size = Pt(11)
        rPr = normal.element.get_or_add_rPr()
        rFonts = OxmlElement("w:rFonts")
        rFonts.set(qn("w:ascii"), font_name)
        rFonts.set(qn("w:hAnsi"), font_name)
        rFonts.set(qn("w:cs"), font_name)
        rFonts.set(qn("w:eastAsia"), font_name)
        rPr.append(rFonts)
    except Exception:
        pass

    # 2. Body Paragraphs
    for p in doc.paragraphs:
        for r in p.runs:
            r.font.name = font_name
            rPr = r._r.get_or_add_rPr()
            for child in list(rPr):
                if child.tag.endswith("rFonts"):
                    rPr.remove(child)
            rFonts = OxmlElement("w:rFonts")
            rFonts.set(qn("w:ascii"), font_name)
            rFonts.set(qn("w:hAnsi"), font_name)
            rFonts.set(qn("w:cs"), font_name)
            rFonts.set(qn("w:eastAsia"), font_name)
            rPr.append(rFonts)

    # 3. Table Cells
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.name = font_name
                        rPr = r._r.get_or_add_rPr()
                        for child in list(rPr):
                            if child.tag.endswith("rFonts"):
                                rPr.remove(child)
                        rFonts = OxmlElement("w:rFonts")
                        rFonts.set(qn("w:ascii"), font_name)
                        rFonts.set(qn("w:hAnsi"), font_name)
                        rFonts.set(qn("w:cs"), font_name)
                        rFonts.set(qn("w:eastAsia"), font_name)
                        rPr.append(rFonts)


def synthesize_video_scenes_with_gemini(api_key, data):
    subject = data.get("subject", "មុខវិជ្ជា")
    grade = data.get("grade", "ថ្នាក់ទី")
    lesson_title = data.get("lessonTitle", "មេរៀន")
    duration = data.get("duration", "៥០ នាទី")
    lesson_content = data.get("lessonContent", "")
    objectives = data.get("objectives", {})
    key_takeaways = data.get("keyTakeaways", [])

    system_prompt = f"""You are an elite Educational Video Producer, MoEYS Pedagogical Coach, and Scriptwriter for វីដេអូបង្រៀនs in Cambodia.
Generate a structured, in-depth **10-SCENE Micro-Lecture Educational Video Script (5 to 8 minutes total)** in 100% fluent, engaging, and professional pedagogical Khmer for:
- Lesson Title: «{lesson_title}»
- Subject & Grade: {subject} {grade}
- Duration: {duration}
- Reference Material / Summary: {lesson_content[:3000]}
- Objectives: {json.dumps(objectives, ensure_ascii=False)}

CRITICAL DURATION & NARRATION LENGTH REQUIREMENT (៥ ទៅ ៦ នាទី យ៉ាងតិច):
- The entire video micro-lecture across all 10 scenes MUST have a total speaking time of at least 5 to 6 minutes.
- For EVERY scene, the "narration" property MUST be rich, extensive, and comprehensive (at least 5 to 8 full sentences in pedagogical Khmer, approximately 70 to 100 words per scene).
- It must provide deep teacher explanations, step-by-step logic, real-world examples, and actionable guidance so each scene speaks naturally for 30 to 45 seconds.
- Do NOT provide short 1-2 sentence summaries; write full, immersive, spoken Khmer teacher explanations.

MANDATORY 10 SCENES STRUCTURE (100% Khmer, Font: Kantumruy Pro compatible):
1. Scene 1 (0:00 - 0:45): 🎯 សេចក្តីផ្តើម & គោលបំណង (Engaging hook question, real-world puzzle, 2-3 clear lesson objectives)
2. Scene 2 (0:45 - 1:30): 🔬 ទ្រឹស្តីស្នូល & និយមន័យគ្រឹះ (Core theory & foundational definitions)
3. Scene 3 (1:30 - 2:15): 📖 ការបកស្រាយនិយមន័យ & យន្តការ (Deep explanation of definitions & scientific mechanisms)
4. Scene 4 (2:15 - 3:00): 📐 បង្ហាញលម្អិតទ្រឹស្តី & រូបមន្តគន្លឹះ (Detailed breakdown of principles, formulas & laws)
5. Scene 5 (3:00 - 3:45): 🧠 ការពន្យល់ស៊ីជម្រៅ & ការផ្សារភ្ជាប់ (Deep conceptual connections, analogies & logic)
6. Scene 6 (3:45 - 4:30): 📌 ចំណុចសំខាន់ៗបន្ថែមក្នុងមេរៀន (Essential additional concepts & key takeaways)
7. Scene 7 (4:30 - 5:15): ⚡ ការវិភាគបាតុភូត & ដំណើរការ (Phenomena analysis & step-by-step process breakdown)
8. Scene 8 (5:15 - 6:00): ⚠️ គន្លឹះចងចាំ & ចំណុចងាយយល់ច្រឡំ (Memory tips, common pitfalls & misconceptions to avoid)
9. Scene 9 (6:00 - 7:00): 💡 ឧទាហរណ៍ជាក់ស្តែង & ការអនុវត្តដោះស្រាយ (Worked practical examples & problem-solving walkthrough)
10. Scene 10 (7:00 - 8:00): 📝 សង្ខេបមេរៀន & ការត្រៀម Pre-Test (Synthesis, Flipped Learning in-class prep & 10-Question Pre-Test QCM Call-to-Action via Google Form)

Return ONLY a valid JSON array of exactly 10 scene objects. Every object MUST have these properties:
- "id": integer 1 to 10
- "name": string (e.g. "ឈុតទី ១: សេចក្តីផ្តើម & គោលបំណង")
- "timeRange": string (e.g. "0:00 - 0:45")
- "badge": string (e.g. "🎯 សេចក្តីផ្តើម")
- "title": string (short punchy slide title in Khmer)
- "subtitle": string (subheading in Khmer)
- "bullets": array of exactly 3 strings (crisp Khmer bullet points for slide)
- "narration": string (long, extensive, in-depth spoken Khmer explanation with 70-100 words for ~35 seconds speech)
- "colorTheme": string (hex color, e.g. "#0284c7")
"""

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": system_prompt}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json"
        }
    }

    candidate_endpoints = [
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}",
        f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={api_key}",
    ]

    last_error = None
    for endpoint in candidate_endpoints:
        try:
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=360) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                text_content = res_data["candidates"][0]["content"]["parts"][0]["text"]
                
                # Robust parsing
                clean = text_content.strip()
                if clean.startswith("```"):
                    clean = clean.split("\n", 1)[1].rsplit("\n", 1)[0]
                first_b = clean.find("[")
                last_b = clean.rfind("]")
                if first_b != -1 and last_b != -1:
                    clean = clean[first_b:last_b+1]
                parsed = json.loads(clean)
                if isinstance(parsed, list) and len(parsed) >= 5:
                    return parsed
                elif isinstance(parsed, dict) and "scenes" in parsed:
                    return parsed["scenes"]
        except Exception as e:
            last_error = str(e)
            continue

    raise Exception(f"Failed to generate 10-scene video script via Gemini: {last_error}")


@app.route("/api/ai/video-script", methods=["POST"])
def generate_ai_video_script_route():
    data = request.json or {}
    api_key = data.get("apiKey") or os.environ.get("GEMINI_API_KEY") or DEFAULT_SYSTEM_GEMINI_KEY
    
    if not api_key:
        return jsonify({"error": "No Gemini API Key provided"}), 400

    try:
        scenes = synthesize_video_scenes_with_gemini(api_key, data)
        return jsonify({"success": True, "scenes": scenes})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
import tempfile
try:
    TTS_CACHE_DIR = os.path.join(BASE_DIR, "scratch", "tts_cache")
    os.makedirs(TTS_CACHE_DIR, exist_ok=True)
except Exception:
    TTS_CACHE_DIR = os.path.join(tempfile.gettempdir(), "alps_tts_cache")
    try:
        os.makedirs(TTS_CACHE_DIR, exist_ok=True)
    except Exception:
        pass

async def generate_edge_tts_bytes(text, voice="km-KH-PisethNeural", rate="+12%", pitch="+0Hz"):
    import edge_tts
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    audio_bytes = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_bytes.extend(chunk["data"])
    return bytes(audio_bytes)

@app.route("/api/tts/khmer", methods=["GET", "POST"])
def tts_khmer_route():
    text = ""
    voice_key = "piseth"
    rate_val = "+12%"
    pitch_val = "+0Hz"
    
    if request.method == "POST":
        data = request.json or {}
        text = data.get("text", "")
        voice_key = data.get("voice", "piseth")
        rate_val = data.get("rate", "+12%")
        pitch_val = data.get("pitch", "+0Hz")
    else:
        text = request.args.get("text", "")
        voice_key = request.args.get("voice", "piseth")
        rate_val = request.args.get("rate", "+12%")
        pitch_val = request.args.get("pitch", "+0Hz")
    
    text = text.strip()
    if not text:
        return jsonify({"error": "No text provided"}), 400

    # Determine neural voice & pitch character mapping
    voice_key_str = str(voice_key).lower().strip()
    voice_name = "km-KH-PisethNeural"
    
    if voice_key_str in ["sreymom", "female", "female_teacher"]:
        voice_name = "km-KH-SreymomNeural"
        if pitch_val == "+0Hz":
            pitch_val = "+0Hz"
    elif voice_key_str in ["storyteller", "expressive_storyteller"]:
        voice_name = "km-KH-SreymomNeural"
        if pitch_val == "+0Hz":
            pitch_val = "-4Hz"
        if rate_val == "+12%":
            rate_val = "+2%"
    elif voice_key_str in ["young_student", "student"]:
        voice_name = "km-KH-PisethNeural"
        if pitch_val == "+0Hz":
            pitch_val = "+26Hz"
        if rate_val == "+12%":
            rate_val = "+16%"
    elif voice_key_str in ["elder_scholar", "scholar", "elder"]:
        voice_name = "km-KH-PisethNeural"
        if pitch_val == "+0Hz":
            pitch_val = "-16Hz"
        if rate_val == "+12%":
            rate_val = "-6%"
    elif voice_key_str in ["commercial_pro", "broadcaster"]:
        voice_name = "km-KH-PisethNeural"
        if pitch_val == "+0Hz":
            pitch_val = "+6Hz"
        if rate_val == "+12%":
            rate_val = "+18%"
    elif "sreymom" in voice_key_str or "ស្រីមុំ" in str(voice_key):
        voice_name = "km-KH-SreymomNeural"
    elif "piseth" in voice_key_str or "ពិសិដ្ឋ" in str(voice_key):
        voice_name = "km-KH-PisethNeural"

    # MD5 Caching for instant sub-millisecond response
    cache_key = hashlib.md5(f"{voice_name}_{rate_val}_{pitch_val}_{text}".encode("utf-8")).hexdigest()
    cache_path = os.path.join(TTS_CACHE_DIR, f"{cache_key}.mp3")
    if os.path.exists(cache_path) and os.path.getsize(cache_path) > 1000:
        with open(cache_path, "rb") as f:
            audio_data = f.read()
        response = Response(audio_data, mimetype="audio/mpeg")
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    try:
        # High quality Edge Neural TTS (Piseth & Sreymom with dynamic pitch/rate profiles)
        audio_data = asyncio.run(generate_edge_tts_bytes(text, voice_name, rate=rate_val, pitch=pitch_val))
        if audio_data and len(audio_data) > 500:
            try:
                with open(cache_path, "wb") as f:
                    f.write(audio_data)
            except Exception:
                pass
            response = Response(audio_data, mimetype="audio/mpeg")
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Cache-Control"] = "public, max-age=86400"
            return response
    except Exception as edge_err:
        print("[Edge TTS Notice, falling back to Google TTS]", edge_err)

    # Fallback to Google TTS if needed
    try:
        chunks = []
        current = ""
        sentences = re.split(r'([។\n!?]+)', text)
        for part in sentences:
            if not part:
                continue
            if len(current) + len(part) < 140:
                current += part
            else:
                if current.strip():
                    chunks.append(current.strip())
                current = part
        if current.strip():
            chunks.append(current.strip())
        
        if not chunks:
            chunks = [text[:140]]

        all_bytes = bytearray()
        for chunk in chunks:
            if not chunk.strip():
                continue
            url = "https://translate.google.com/translate_tts?ie=UTF-8&tl=km&client=tw-ob&q=" + urllib.parse.quote(chunk)
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                all_bytes.extend(resp.read())

        audio_data = bytes(all_bytes)
        if audio_data:
            try:
                with open(cache_path, "wb") as f:
                    f.write(audio_data)
            except Exception:
                pass
        response = Response(audio_data, mimetype="audio/mpeg")
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response
    except Exception as e:
        return jsonify({"error": str(e)}), 500


def _kh_digit_val(ch):
    km = {"១": 1, "២": 2, "៣": 3, "៤": 4, "៥": 5, "៦": 6, "៧": 7, "៨": 8, "៩": 9}
    if ch in km:
        return km[ch]
    try:
        return int(ch)
    except Exception:
        return 0


def _parse_aligned_qa_segments(raw_text, kind):
    txt = str(raw_text or "").strip()
    if not txt:
        return {"pre": "", "items": {}, "post": ""}

    normalized = txt.replace("\r\n", "\n")
    if kind == "teacher":
        normalized = re.sub(r"([^\n])\s+(«\s*(?:សំណួរទី\s*)?[១-៩1-9]\s*[\.\)៖:])", r"\1\n\2", normalized)
        normalized = re.sub(r"([^\n«])\s+([២-៩2-9]\s*[\.\)]\s+[^\d\n])", r"\1\n\2", normalized)
    elif kind == "content":
        normalized = re.sub(r"([^\n])\s+((?:[•\-]\s*)?(?:ចម្លើយទី|Answer)\s*[១-៩1-9]\s*[៖:])", r"\1\n\2", normalized, flags=re.IGNORECASE)
    elif kind == "student":
        normalized = re.sub(r"([^\n])\s+((?:[•\-]\s*)?(?:សំណួរទី|ចម្លើយទី|Question|Q)\s*[១-៩1-9]\s*[៖:])", r"\1\n\2", normalized, flags=re.IGNORECASE)

    lines = normalized.split("\n")
    pre_lines, post_lines = [], []
    items = {}
    mode = "pre"
    cur_idx = 0
    closing_content_re = re.compile(r"^[•\-▪▫▸►✔✅]\s*(?:ក្បួនគន្លឹះ|ការសំយោគ|ចំណុចសម្គាល់|សង្ខេបរួម|ការឆ្លុះបញ្ចាំង|ខ្លឹមសារសកម្មភាព|លទ្ធផល|កិច្ចការ|សម្គាល់)", re.IGNORECASE)

    for raw_line in lines:
        trimmed = raw_line.strip()
        if not trimmed:
            if mode == "pre" and pre_lines:
                pre_lines.append("")
            elif mode == "post" and post_lines:
                post_lines.append("")
            continue

        matched_num = 0
        if mode != "post":
            if kind == "teacher":
                m = re.match(r"^(?:[•\-]\s*)?(?:«\s*)?(?:សំណួរទី\s*)?([១-៩1-9])\s*[\.\)៖:](?:\s|$)", trimmed)
                if m:
                    matched_num = _kh_digit_val(m.group(1))
            elif kind == "content":
                m = re.match(r"^(?:[•\-]\s*)?(?:ចម្លើយទី|Answer)\s*([១-៩1-9])\s*[៖:]", trimmed, flags=re.IGNORECASE) or re.match(r"^(?:[•\-]\s*)?([១-៩1-9])\s*[\.\)]\s+", trimmed)
                if m:
                    matched_num = _kh_digit_val(m.group(1))
            elif kind == "student":
                m = re.match(r"^(?:[•\-]\s*)?(?:សំណួរទី|ចម្លើយទី|Question|Q)\s*([១-៩1-9])\s*[៖:]", trimmed, flags=re.IGNORECASE) or re.match(r"^(?:[•\-]\s*)?([១-៩1-9])\s*[\.\)]\s+", trimmed)
                if m:
                    matched_num = _kh_digit_val(m.group(1))

        if matched_num > 0 and ((mode == "pre" and matched_num == 1) or (mode == "item" and cur_idx < matched_num <= cur_idx + 2)):
            mode = "item"
            cur_idx = matched_num
            items.setdefault(cur_idx, []).append(trimmed)
            continue

        if mode == "item" and cur_idx >= 2:
            is_bullet = bool(re.match(r"^[•▪▫▸►✔✅]", trimmed))
            if kind == "teacher" and is_bullet:
                mode = "post"
                post_lines.append(trimmed)
                continue
            if kind == "student" and (is_bullet or re.match(r"^[\-]\s*(?:តំណាងក្រុម|សិស្ស|ចូលរួម|Brain Break|Gallery Walk|Breakout)", trimmed, flags=re.IGNORECASE)):
                mode = "post"
                post_lines.append(trimmed)
                continue
            if kind == "content" and closing_content_re.match(trimmed):
                mode = "post"
                post_lines.append(trimmed)
                continue

        if mode == "pre":
            pre_lines.append(trimmed)
        elif mode == "item":
            items[cur_idx].append(trimmed)
        else:
            post_lines.append(trimmed)

    return {
        "pre": "\n".join(pre_lines).strip(),
        "items": {k: "\n".join(v).strip() for k, v in items.items()},
        "post": "\n".join(post_lines).strip(),
    }


def split_step_into_aligned_rows(step):
    raw_t = step.get("teacherActivity", "")
    raw_c = step.get("contentSummary", "")
    raw_s = step.get("studentActivity", "")
    t = _parse_aligned_qa_segments(raw_t, "teacher")
    c = _parse_aligned_qa_segments(raw_c, "content")
    s = _parse_aligned_qa_segments(raw_s, "student")
    t_keys = sorted(t["items"].keys())
    c_keys = sorted(c["items"].keys())
    s_keys = sorted(s["items"].keys())
    if len(t_keys) < 2 or (len(c_keys) < 2 and len(s_keys) < 2):
        return [{"teacher": raw_t, "content": raw_c, "student": raw_s}]

    all_keys = sorted(set(t_keys) | set(c_keys) | set(s_keys))
    rows = []
    if t["pre"] or c["pre"] or s["pre"]:
        rows.append({"teacher": t["pre"], "content": c["pre"], "student": s["pre"]})
    for k in all_keys:
        rows.append({
            "teacher": t["items"].get(k, ""),
            "content": c["items"].get(k, ""),
            "student": s["items"].get(k, ""),
        })
    if t["post"] or c["post"] or s["post"]:
        rows.append({"teacher": t["post"], "content": c["post"], "student": s["post"]})
    return rows


@app.route("/api/export/docx", methods=["POST"])
def export_docx():
    data = request.json or {}
    if not data:
        return jsonify({"error": "No lesson plan data provided"}), 400

    doc = Document()
    
    # Page setup (margins 0.6 inch)
    for section in doc.sections:
        section.top_margin = Inches(0.6)
        section.bottom_margin = Inches(0.6)
        section.left_margin = Inches(0.6)
        section.right_margin = Inches(0.6)

    # National Motto
    p_motto1 = doc.add_paragraph()
    p_motto1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p_motto1.add_run("ព្រះរាជាណាចក្រកម្ពុជា")
    r1.bold = True
    r1.font.size = Pt(14)

    p_motto2 = doc.add_paragraph()
    p_motto2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = p_motto2.add_run("ជាតិ សាសនា ព្រះមហាក្សត្រ\n***")
    r2.bold = True
    r2.font.size = Pt(12)

    is_flipped = is_flipped_learning_request(data) or data.get("templateType") == "flipped_learning"
    is_bd = not is_flipped and (is_backward_design_request(data) or data.get("templateType") == "backward_design" or bool(data.get("stage1")))

    if not is_flipped:
        # Meta Table (School, Teacher, Subject, Date)
        meta_table = doc.add_table(rows=2, cols=2)
        meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        meta_table.autofit = True
        
        # Row 0
        c00 = meta_table.cell(0, 0)
        c00.text = f"គ្រឹះស្ថានសិក្សា៖ {data.get('school', '')}\nគ្រូបង្រៀន៖ {data.get('teacher', '')}"
        
        c01 = meta_table.cell(0, 1)
        p01 = c01.paragraphs[0]
        p01.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p01.text = f"{data.get('dateStr', '')}\nរយៈពេល៖ {data.get('duration', '')}"

        # Row 1
        c10 = meta_table.cell(1, 0)
        c10.text = f"មុខវិជ្ជា៖ {data.get('subject', '')} | កម្រិត៖ {data.get('grade', '')}"
        
        doc.add_paragraph()

        # Main Title
        p_title = doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_text = data.get("templateTitle") or ("កិច្ចតែងការបង្រៀន (តាមបែបត្រឡប់ - Backward Design / UbD)" if is_bd else "កិច្ចតែងការបង្រៀន")
        r_title = p_title.add_run(title_text)
        r_title.bold = True
        r_title.underline = True
        r_title.font.size = Pt(15)

        if data.get("chapter"):
            p_ch = doc.add_paragraph()
            p_ch.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_ch = p_ch.add_run(f"« {data.get('chapter')} »")
            r_ch.bold = True
            r_ch.font.size = Pt(12)

        p_les = doc.add_paragraph()
        p_les.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_les = p_les.add_run(f"{data.get('lessonTitle', '')}")
        r_les.bold = True
        r_les.font.size = Pt(13)

    # Pre-Test QCM Builder
    def _add_docx_pretest():
        qcm_list = data.get("preTestQCM") or data.get("preTest") or generate_pretest_qcm_python(data.get("subject", ""), data.get("grade", ""), data.get("lessonTitle", ""), data.get("mainPoints", []))
        p_qcm_h = doc.add_paragraph()
        r_qcm_h = p_qcm_h.add_run("វិញ្ញាសាស្ទង់សមត្ថភាពមុនម៉ោង (Pre-Test QCM ៥ សំណួរ)")
        r_qcm_h.bold = True
        r_qcm_h.font.size = Pt(12)

        p_form = doc.add_paragraph()
        p_form.add_run("វិញ្ញាសាស្ទង់សមត្ថភាពចំណេះដឹងគន្លឹះ និងគោលគំនិតបុរេលក្ខខណ្ឌ").italic = True

        answer_keys = []
        for idx, q in enumerate(qcm_list):
            q_num = q.get("number", idx + 1)
            opts = q.get("options", {})
            answer_keys.append(f"ស.{q_num}: {q.get('correctAnswer', 'A')}")

            p_q = doc.add_paragraph()
            p_q.add_run(f"សំណួរទី {q_num} : ").bold = True
            p_q.add_run(q.get("question", ""))

            doc.add_paragraph(f"    ក. {opts.get('A', opts.get('ក', ''))}        ខ. {opts.get('B', opts.get('ខ', ''))}")
            doc.add_paragraph(f"    គ. {opts.get('C', opts.get('គ', ''))}        ឃ. {opts.get('D', opts.get('ឃ', ''))}")
            if q.get("explanation"):
                p_exp = doc.add_paragraph(f"    💡 ពន្យល់៖ {q.get('explanation')}")
                p_exp.italic = True

        p_ans = doc.add_paragraph()
        p_ans.add_run(f"🔑 បន្ទះចម្លើយត្រឹមត្រូវ (Pre-Test Answer Keys)៖ {' | '.join(answer_keys)}").bold = True
        doc.add_paragraph()

    # Post-Test MCQ Builder
    def _add_docx_posttest():
        post_test_list = data.get("postTestMCQ") or data.get("postTest") or generate_posttest_mcq_python(data.get("subject", ""), data.get("grade", ""), data.get("lessonTitle", ""), data.get("mainPoints", []))
        p_post_h = doc.add_paragraph()
        p_post_h.add_run("វិញ្ញាសាវាយតម្លៃបញ្ចប់ Post-Test (MCQ ៥ សំណួរ)").bold = True
        p_post_h.runs[0].font.size = Pt(12)

        p_post_form = doc.add_paragraph()
        p_post_form.add_run("វិញ្ញាសាវាយតម្លៃកម្រិតវាស់ស្ទង់សមត្ថភាពក្រោយរៀន (Post-Test Learning Assessment)").italic = True

        post_answer_keys = []
        for idx, q in enumerate(post_test_list):
            q_num = q.get("number", idx + 1)
            opts = q.get("options", {})
            post_answer_keys.append(f"ស.{q_num}: {q.get('correctAnswer', 'A')}")

            p_q = doc.add_paragraph()
            p_q.add_run(f"សំណួរទី {q_num} : ").bold = True
            p_q.add_run(q.get("question", ""))

            doc.add_paragraph(f"    ក. {opts.get('A', opts.get('ក', ''))}        ខ. {opts.get('B', opts.get('ខ', ''))}")
            doc.add_paragraph(f"    គ. {opts.get('C', opts.get('គ', ''))}        ឃ. {opts.get('D', opts.get('ឃ', ''))}")
            if q.get("explanation"):
                p_exp = doc.add_paragraph(f"    💡 ពន្យល់៖ {q.get('explanation')}")
                p_exp.italic = True

        p_post_ans = doc.add_paragraph()
        p_post_ans.add_run(f"🔑 បន្ទះចម្លើយត្រឹមត្រូវ Post-Test (Answer Keys)៖ {' | '.join(post_answer_keys)}").bold = True
        doc.add_paragraph()

    if is_flipped:
        steps = data.get("steps", [])
        objectives = data.get("objectives", {})

        # Main Title
        p_title = doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_title = p_title.add_run("កិច្ចតែងការបង្រៀនតាមបែបត្រឡប់")
        r_title.bold = True
        r_title.underline = True
        r_title.font.size = Pt(15)

        # Higher-Ed Metadata Table
        meta_table = doc.add_table(rows=1, cols=2)
        meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        c0 = meta_table.cell(0, 0)
        c0.text = f"មុខវិជ្ជា៖ {data.get('subject', 'ចិត្តវិទ្យាអប់រំ')}\nចំនួនក្រេឌីត៖ {data.get('credits', '៣ ក្រេឌីត (៣-០-៦)')}\nឆ្នាំទី៖ {data.get('year', '១')}   ឆមាសទី៖ {data.get('semester', '២')}"
        c1 = meta_table.cell(0, 1)
        c1.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        c1.text = f"រយៈពេល៖ {data.get('duration', '១៨០ នាទី')}\nគ្រូឧទ្ទេស៖ {data.get('teacher', 'កែម បូរី')}\n{data.get('dateStr', '')}"
        doc.add_paragraph()

        # Lesson Title
        p_les = doc.add_paragraph()
        r_les = p_les.add_run(f"ចំណងជើងមេរៀន៖ {data.get('lessonTitle', '')}")
        r_les.bold = True
        r_les.font.size = Pt(13)
        doc.add_paragraph()

        # Section 1: Objectives
        p_obj_h = doc.add_paragraph()
        r_obj_h = p_obj_h.add_run("១. វត្ថុបំណង")
        r_obj_h.bold = True
        r_obj_h.font.size = Pt(12)
        doc.add_paragraph("បន្ទាប់ពីរៀនមេរៀននេះចប់ គរុនិស្សិតនឹង៖").italic = True

        doc.add_paragraph().add_run("• វិជ្ជាសម្បទា៖").bold = True
        for k in objectives.get("knowledge", []):
            doc.add_paragraph(f"  • {k}")

        doc.add_paragraph().add_run("• បំណិនសម្បទា៖").bold = True
        for s in objectives.get("skills", []):
            doc.add_paragraph(f"  • {s}")

        doc.add_paragraph().add_run("• ចរិយាសម្បទា៖").bold = True
        for a in objectives.get("attitudes", []):
            doc.add_paragraph(f"  • {a}")
        doc.add_paragraph()

        # Section 2: Materials
        p_mat_h = doc.add_paragraph()
        p_mat_h.add_run("២. សម្ភារឧបទេស").bold = True
        p_mat_h.runs[0].font.size = Pt(12)
        doc.add_paragraph("កិច្ចតែងការបង្រៀន វីដេអូបង្រៀន បុរេតេស្ត តេស្តបញ្ចប់ និងកិច្ចការផ្ទះ")
        mats = data.get("materials", {})
        doc.add_paragraph(f"• សម្រាប់គ្រូ៖ {', '.join(mats.get('teacher', []))}")
        doc.add_paragraph(f"• សម្រាប់និស្សិត៖ {', '.join(mats.get('student', []))}")
        doc.add_paragraph()

        # Section 3: Method
        p_mth_h = doc.add_paragraph()
        p_mth_h.add_run("៣. វិធីសាស្រ្ដបង្រៀន").bold = True
        p_mth_h.runs[0].font.size = Pt(12)
        m_title = data.get("method") or "ការរៀនបែបត្រឡប់"
        m_type = detect_method_type(m_title)
        doc.add_paragraph(f"• វិធីសាស្រ្តបង្រៀន៖ {m_title}").runs[0].bold = True
        doc.add_paragraph("• គំរូ និងទម្រង់រៀបចំការរៀន៖ ការរៀនបែបត្រឡប់ (Flipped Learning Model ៥ ជំហាន: ៣% - ៧% - ១០% - ៧៥% - ៥%) — ផ្សារភ្ជាប់ការស្វ័យសិក្សាត្រៀមមុនម៉ោង (Pre-Class តាមវីដេអូបង្រៀន Micro-Lecture NotebookLM និងបុរេតេស្ត Pre-Test QCM) ជាមួយការរៀនសកម្មក្នុងថ្នាក់ (In-Class Active Learning ៧៥%)។")
        doc.add_paragraph("• ដំណាក់កាលអនុវត្តវិធីសាស្ត្រក្នុងថ្នាក់៖")
        if m_type == "pbl":
            phases = [
                "ជំហានទី ២ (៧%): ពិនិត្យការយល់ដឹងពីផ្ទះ ស្រាយចម្ងល់ Muddiest Points និងភ្ជាប់ទ្រឹស្តីទៅបញ្ហាជាក់ស្តែង",
                "ជំហានទី ៣ (១០%): គ្រូចោទសំណួរតម្រង់ទិស និងប្រគល់ «សន្លឹកបេសកកម្មដោះស្រាយបញ្ហា (Challenge Scenario)»",
                "ជំហានទី ៤ (៧៥% - Core Active Learning): PBL ៤ ដំណាក់កាល (វិភាគបញ្ហា, សហការដោះស្រាយលើ Flipchart, ការពារដំណោះស្រាយ, វាយតម្លៃតាម Rubric)",
                "ជំហានទី ៥ (៥%): ឆ្លុះបញ្ចាំង Exit Ticket 3-2-1 និងដាក់កិច្ចការបញ្ហាស្រាវជ្រាវបន្ត"
            ]
        elif m_type in ("jigsaw", "cooperative"):
            phases = [
                "ជំហានទី ២ (៧%): ពិនិត្យ Pre-Test ស្រាយចម្ងល់ Muddiest Points ពីការស្វ័យសិក្សាតាមវីដេអូ",
                "ជំហានទី ៣ (១០%): បែងចែកក្រុមដើម (Home Groups) និងចាត់តាំងក្រុមអ្នកជំនាញ (Expert Groups)",
                "ជំហានទី ៤ (៧៥% - Core Active Learning): Jigsaw ៤ ដំណាក់កាល (ក្រុមអ្នកជំនាញវិភាគស៊ីជម្រៅ, ត្រឡប់ទៅក្រុមដើមបង្រៀនគ្នា, ចងក្រង Concept Map លើ Flipchart, Gallery Walk)",
                "ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 សង្ខេបចំណេះដឹង និងកិច្ចការផ្ទះ"
            ]
        elif m_type == "5e":
            phases = [
                "Engage (ជំហានទី ១ ៣% & ជំហានទី ២ ៧%): ស្វ័យសិក្សាតាមវីដេអូ Micro-Lecture, Pre-Test QCM, និងដោះស្រាយ Muddiest Points",
                "Explore (ជំហានទី ៣ - ១០%): សិស្សធ្វើការជាក្រុម អនុវត្តបេសកកម្ម Challenge Scenario / ពិសោធន៍ជាក់ស្តែង",
                "Explain & Elaborate (ជំហានទី ៤ - ៧៥%): ក្រុមសិស្សពន្យល់របកគំហើញ និងពង្រីកចំណេះដឹងដោះស្រាយបញ្ហាថ្មីលើ Flipchart A0",
                "Evaluate (ជំហានទី ៥ - ៥%): Exit Ticket 3-2-1, Rubric សហការ ៤ កម្រិត និងកម្រងសំណួរ Post-Test MCQ"
            ]
        elif m_type == "direct":
            phases = [
                "Pre-Class & ជំហានទី ២ (៧%): I Do ផ្នែកទ្រឹស្តីមូលដ្ឋានបានរៀនតាមវីដេអូពីផ្ទះ; គ្រូបំភ្លឺចំណុចពិបាក (Mini-Modeling) តាម Muddiest Points",
                "ជំហានទី ៣ (១០%): We Do (គ្រូនាំធ្វើ) — គ្រូនាំសិស្សអនុវត្តលំហាត់គំរូគន្លឹះរួមគ្នាដើម្បីពង្រឹងក្បួនខ្នាត",
                "ជំហានទី ៤ (៧៥% - Core Active Learning): Intensive You Do (អនុវត្តជាដៃគូ, អនុវត្តជាក្រុមលើស្ថានភាពស្មុគស្មាញ, បង្ហាញ & កែកំហុស, ស្វ័យវាយតម្លៃ)",
                "ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 ស្ទង់ភាពស្ទាត់ជំនាញ និងលំហាត់ពង្រឹងសមត្ថភាពបន្ត"
            ]
        else:
            phases = [
                "ជំហានទី ២ (៧%): សិស្សលើកឡើង Muddiest Points ពីផ្ទះ គ្រូដើរតួជា Facilitator សម្របសម្រួលបំភ្លឺ",
                "ជំហានទី ៣ (១០%): គ្រូចោទ ៤ សំណួរដាស់ការត្រិះរិះ និងប្រគល់កិច្ចការស្វ័យសិក្សាជាក្រុម",
                "ជំហានទី ៤ (៧៥% - Core Active Learning): សិស្សរៀនដោយស្វ័យភាព (TTT 30% / STT 70%, សហការផលិតស្នាដៃលើ Flipchart, ការពារ និងឆ្លុះបញ្ចាំង Metacognition)",
                "ជំហានទី ៥ (៥%): Exit Ticket 3-2-1 ស្ទង់មតិសិស្សលើការយល់ដឹង និងកិច្ចការស្វ័យសិក្សា"
            ]
        for ph in phases:
            doc.add_paragraph(f"  • {ph}")
        doc.add_paragraph()

        # Section 4: In-Class Process (3 Columns)
        p_proc_h = doc.add_paragraph()
        p_proc_h.add_run(f"៤. ដំណើរការបង្រៀន ({data.get('duration', '១៨០ នាទី')})").bold = True
        p_proc_h.runs[0].font.size = Pt(12)

        # 3-column table (with automatic 1-to-1 Q&A horizontal row alignment)
        step_table = doc.add_table(rows=1, cols=3)
        step_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        step_table.style = 'Table Grid'
        headers = ["សកម្មភាពគ្រូ", "ខ្លឹមសារ", "សកម្មភាពសិស្ស"]
        for hi, htext in enumerate(headers):
            cell = step_table.cell(0, hi)
            cell.text = htext
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cell.paragraphs[0].runs[0].bold = True

        for step in steps:
            hdr_cells = step_table.add_row().cells
            c_merge = hdr_cells[0].merge(hdr_cells[2])
            c_merge.text = f"{step.get('stepTitle', '')} ({step.get('duration', '')})"
            if c_merge.paragraphs[0].runs:
                c_merge.paragraphs[0].runs[0].bold = True

            for sub_row in split_step_into_aligned_rows(step):
                row_cells = step_table.add_row().cells
                row_cells[0].text = sub_row["teacher"]
                row_cells[1].text = sub_row["content"]
                if row_cells[1].paragraphs[0].runs:
                    row_cells[1].paragraphs[0].runs[0].bold = True
                row_cells[2].text = sub_row["student"]

        doc.add_paragraph()

        # Signatures
        sig_table = doc.add_table(rows=1, cols=2)
        sig_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        sc0 = sig_table.cell(0, 0)
        sc0.text = "បានឃើញ និងឯកភាព\nប្រធានដេប៉ាតឺម៉ង់ / គណៈគ្រប់គ្រង\n\n\n"
        sc0.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        sc1 = sig_table.cell(0, 1)
        sc1.text = f"{data.get('dateStr', '')}\nហត្ថលេខាគ្រូឧទ្ទេស\n\n\n{data.get('teacher', 'កែម បូរី')}"
        sc1.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_paragraph()

        # Appendix: Pre-Test & Post-Test on the page after signatures
        has_pre = bool(data.get("preTestQCM"))
        has_post = bool(data.get("postTestMCQ"))
        if has_pre or has_post:
            doc.add_page_break()
            p_app = doc.add_paragraph()
            p_app.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_app = p_app.add_run("ឯកសារឧបសម្ព័ន្ធ (Appendix)\nវិញ្ញាសាស្ទង់សមត្ថភាពមុនម៉ោង (Pre-Test) និងតេស្តវាស់ស្ទង់សមត្ថភាព (Post-Test)")
            r_app.bold = True
            r_app.font.size = Pt(13)
            doc.add_paragraph()

            if has_pre:
                _add_docx_pretest()
            if has_post:
                _add_docx_posttest()

    

    elif is_bd:
        stage1 = data.get("stage1", {})
        stage2 = data.get("stage2", {})
        stage3 = data.get("stage3", {})
        activities = stage3.get("learningActivities") or data.get("steps", [])

        # Stage 1
        p_s1 = doc.add_paragraph()
        p_s1.add_run("I. ដំណាក់កាលទី ១ : ការកំណត់លទ្ធផលរំពឹងទុក (Stage 1: Desired Results)").bold = True
        p_s1.runs[0].font.size = Pt(12)
        if stage1.get("establishedGoals"):
            doc.add_paragraph(f"១. គោលបំណងចម្បង៖ {stage1.get('establishedGoals')}")
        
        doc.add_paragraph().add_run("២. ការយល់ដឹងស្នូល & សំណួរគន្លឹះ៖").bold = True
        for u in stage1.get("enduringUnderstandings", []):
            doc.add_paragraph(f"  • {u}")
        for q in stage1.get("essentialQuestions", []):
            doc.add_paragraph(f"  • {q}")

        # Stage 2
        p_s2 = doc.add_paragraph()
        p_s2.add_run("II. ដំណាក់កាលទី ២ : ការកំណត់ភស្តុតាងនៃការវាយតម្លៃ (Stage 2: Assessment Evidence)").bold = True
        p_s2.runs[0].font.size = Pt(12)
        for pt in stage2.get("performanceTasks", []):
            doc.add_paragraph(f"  • {pt}")

        # Stage 3
        p_s3 = doc.add_paragraph()
        p_s3.add_run("III. ដំណាក់កាលទី ៣ : ផែនការរៀបចំការបង្រៀន និងរៀន (Stage 3: Learning Plan)").bold = True
        p_s3.runs[0].font.size = Pt(12)
        mats = stage3.get("materials") or data.get("materials", {})
        doc.add_paragraph(f"• សម្ភារឧបទេស៖ គ្រូ៖ {', '.join(mats.get('teacher', []))} | សិស្ស៖ {', '.join(mats.get('student', []))}")

        # Table
        step_table = doc.add_table(rows=1 + len(activities), cols=4)
        step_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        step_table.style = 'Table Grid'
        headers = ["ដំណាក់កាល/ពេល", "សកម្មភាពគ្រូ", "ខ្លឹមសារមេរៀន", "សកម្មភាពសិស្ស"]
        for hi, htext in enumerate(headers):
            cell = step_table.cell(0, hi)
            cell.text = htext
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cell.paragraphs[0].runs[0].bold = True

        for row_idx, step in enumerate(activities, start=1):
            c0 = step_table.cell(row_idx, 0)
            c0.text = f"{step.get('stepTitle', '')}\n({step.get('duration', '')})"
            c0.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            c0.paragraphs[0].runs[0].bold = True

            c1 = step_table.cell(row_idx, 1)
            c1.text = step.get("teacherActivity", "")

            c2 = step_table.cell(row_idx, 2)
            c2.text = step.get("contentSummary", "")
            if c2.paragraphs[0].runs:
                c2.paragraphs[0].runs[0].bold = True

            c3 = step_table.cell(row_idx, 3)
            c3.text = step.get("studentActivity", "")

        doc.add_paragraph()

    else:
        # Standard 5-Step & Flipped
        steps = data.get("steps", [])
        objectives = data.get("objectives", {})

        # Section I: Objectives
        p_obj_h = doc.add_paragraph()
        r_obj_h = p_obj_h.add_run("I. វត្ថុបំណង (Objectives)")
        r_obj_h.bold = True
        r_obj_h.font.size = Pt(12)

        doc.add_paragraph().add_run("១. វិជ្ជាសម្បទា (ចំណេះដឹង)៖").bold = True
        for k in objectives.get("knowledge", []):
            doc.add_paragraph(f"  • {k}")

        doc.add_paragraph().add_run("២. បំណិនសម្បទា (បំណិន)៖").bold = True
        for s in objectives.get("skills", []):
            doc.add_paragraph(f"  • {s}")

        doc.add_paragraph().add_run("៣. ចរិយាសម្បទា (ឥរិយាបថ)៖").bold = True
        for a in objectives.get("attitudes", []):
            doc.add_paragraph(f"  • {a}")

        # Section II: Materials
        p_mat_h = doc.add_paragraph()
        p_mat_h.add_run("II. សម្ភារឧបទេស (Materials)").bold = True
        mats = data.get("materials", {})
        doc.add_paragraph(f"• សម្រាប់គ្រូ៖ {', '.join(mats.get('teacher', []))}")
        doc.add_paragraph(f"• សម្រាប់សិស្ស៖ {', '.join(mats.get('student', []))}")

        # Section III: Method
        p_std_mth = doc.add_paragraph()
        p_std_mth.add_run("III. វិធីសាស្រ្ដបង្រៀន (Teaching Method)").bold = True
        p_std_mth.runs[0].font.size = Pt(12)
        std_m_title = data.get("method") or "សិស្សមជ្ឈមណ្ឌល (Student-Centered Approach)"
        std_m_type = detect_method_type(std_m_title)
        doc.add_paragraph(f"• វិធីសាស្រ្តបង្រៀន៖ {std_m_title}").runs[0].bold = True
        doc.add_paragraph("• ទម្រង់កិច្ចតែងការ៖ កិច្ចតែងការស្តង់ដារ ៥ ជំហាន ក្រសួងអប់រំ យុវជន និងកីឡា (MoEYS Standard 5-Step Process)")
        doc.add_paragraph("• ការរៀបចំដំណាក់កាលគរុកោសល្យក្នុង ៥ ជំហាន៖")
        if std_m_type == "pbl":
            std_phases = [
                "ជំហានទី ២ (រំលឹកមេរៀន): ចោទសួរសំណួររំលឹកជាស្ពានចម្លងផ្សារភ្ជាប់ទៅស្ថានភាពបញ្ហាជាក់ស្តែង",
                "ជំហានទី ៣ (មេរៀនថ្មី): បង្ហាញស្ថានភាពបញ្ហាជាក់ស្តែង (Problem Scenario), សិស្សវិភាគឫសគល់, គ្រូពន្យល់ទ្រឹស្តី/ក្បួនគន្លឹះដោះស្រាយ",
                "ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ៧០% STT): ក្រុមសិស្សដោះស្រាយបញ្ហាលើ Flipchart/ក្ដារឆ្នួន, ធ្វើតេស្តសម្មតិកម្ម, ការពារដំណោះស្រាយ [ការគិតស៊ីជម្រៅ]",
                "ជំហានទី ៥ (កិច្ចការផ្ទះ): ដាក់កិច្ចការបញ្ហាជាក់ស្តែងថ្មីសម្រាប់ដោះស្រាយនៅផ្ទះ និងឆ្លុះបញ្ចាំង Exit Ticket 3-2-1"
            ]
        elif std_m_type == "jigsaw":
            std_phases = [
                "ជំហានទី ២ (រំលឹកមេរៀន): រំលឹកចំណេះដឹងគ្រឹះចាំបាច់សម្រាប់ការសិក្សាផ្នែកជំនាញ",
                "ជំហានទី ៣ (មេរៀនថ្មី): បែងចែកក្រុមអ្នកជំនាញ (Expert Groups) សិក្សាស្វែងយល់ផ្នែករងនីមួយៗនៃមេរៀនថ្មី",
                "ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ៧០% STT): ត្រឡប់ទៅក្រុមដើម (Home Groups) បង្រៀនគ្នា (Jigsaw), ចងក្រង Concept Map លើ Flipchart, និងធ្វើ Gallery Walk",
                "ជំហានទី ៥ (កិច្ចការផ្ទះ): Exit Ticket 3-2-1 សង្ខេបចំណុចសំខាន់ៗ និងលំហាត់ស្រាវជ្រាវ"
            ]
        elif std_m_type == "5e":
            std_phases = [
                "ជំហានទី ១ & ២ (Engage): បំផុសចំណាប់អារម្មណ៍តាមបាតុភូតជាក់ស្តែង និងផ្សារភ្ជាប់មេរៀនចាស់",
                "ជំហានទី ៣ (Explore & Explain): សិស្សរុករក/ពិសោធន៍ជាក្រុម និងពន្យល់របកគំហើញ រួចគ្រូបូកសរុបក្បួនគន្លឹះផ្លូវការ",
                "ជំហានទី ៤ (Elaborate ៧០% STT): អនុវត្តចំណេះដឹងដោះស្រាយលំហាត់/ស្ថានភាពស្មុគស្មាញថ្មី [ជំនាញ 4Cs]",
                "ជំហានទី ៥ (Evaluate): តេស្តរហ័ស Exit Ticket 3-2-1 និងការបូកសរុបវាយតម្លៃ"
            ]
        elif std_m_type == "direct":
            std_phases = [
                "ជំហានទី ២ (រំលឹកមេរៀន): ពិនិត្យចំណេះដឹងបុរេលក្ខខណ្ឌចាំបាច់សម្រាប់ការរៀនក្បួនថ្មី",
                "ជំហានទី ៣ (មេរៀនថ្មី): I Do (គ្រូពន្យល់ & ធ្វើដំណោះស្រាយគំរូមួយជំហានម្តងៗ) + We Do (គ្រូនាំសិស្សអនុវត្តលំហាត់គំរូទី២ រួមគ្នា)",
                "ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ៧០% STT): You Do (សិស្សអនុវត្តដោះស្រាយលំហាត់ពីងាយទៅពិបាកដោយឯករាជ្យ ឬជាដៃគូ, គ្រូផ្តល់ Feedback ភ្លាមៗ)",
                "ជំហានទី ៥ (កិច្ចការផ្ទះ): ដាក់លំហាត់អនុវត្តបន្ថែមសម្រាប់ពង្រឹងភាពស្ទាត់ជំនាញ (Fluency) នៅផ្ទះ"
            ]
        else:
            std_phases = [
                "ជំហានទី ២ (រំលឹកមេរៀន): សិស្សរំលឹក និងសង្ខេបមេរៀនចាស់ គ្រូដើរតួជាអ្នកសម្របសម្រួល",
                "ជំហានទី ៣ (មេរៀនថ្មី): Guided Discovery — គ្រូប្រើសំណួរគន្លឹះចំហជំរុញឱ្យសិស្សរុករក និងបង្កើតនិយមន័យដោយខ្លួនឯង",
                "ជំហានទី ៤ (ពង្រឹងពុទ្ធិ ៧០% STT): ច្បាប់ TTT 30% / STT 70% — សិស្សធ្វើការជាក្រុមអនុវត្តជាក់ស្តែង ការពារលើ Flipchart [ជំនាញ 4Cs]",
                "ជំហានទី ៥ (កិច្ចការផ្ទះ): Exit Ticket 3-2-1 និងការស្រាវជ្រាវបន្តតាមចំណាប់អារម្មណ៍"
            ]
        for ph in std_phases:
            doc.add_paragraph(f"  • {ph}")
        doc.add_paragraph()

        # In-Class Process Table (Exact 3-Column MoEYS Standard Layout with 1-to-1 Q&A Alignment)
        p_steps_h = doc.add_paragraph()
        p_steps_h.add_run("IV. ដំណើរការបង្រៀន និងរៀនក្នុងថ្នាក់ (Teaching Process)").bold = True
        p_steps_h.runs[0].font.size = Pt(12)

        step_table = doc.add_table(rows=1, cols=3)
        step_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        step_table.style = 'Table Grid'
        headers = ["សកម្មភាពគ្រូ", "ខ្លឹមសារ", "សកម្មភាពសិស្ស"]
        for hi, htext in enumerate(headers):
            cell = step_table.cell(0, hi)
            cell.text = htext
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cell.paragraphs[0].runs[0].bold = True

        for step in steps:
            hdr_cells = step_table.add_row().cells
            hdr_cells[0].text = ""
            hdr_cells[1].text = f"{step.get('stepTitle', '')} ({step.get('duration', '')})"
            hdr_cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            if hdr_cells[1].paragraphs[0].runs:
                hdr_cells[1].paragraphs[0].runs[0].bold = True
            hdr_cells[1]._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="FEF08A"/>'))
            hdr_cells[2].text = ""

            for sub_row in split_step_into_aligned_rows(step):
                row_cells = step_table.add_row().cells
                row_cells[0].text = sub_row["teacher"]
                row_cells[1].text = sub_row["content"]
                if row_cells[1].paragraphs[0].runs:
                    row_cells[1].paragraphs[0].runs[0].bold = True
                row_cells[2].text = sub_row["student"]

        doc.add_paragraph()

    if not is_flipped:
        # Adaptive Signatures Table closing the Lesson Plan (Higher-Ed/TEC vs Primary/Secondary)
        grade_l = str(data.get("grade", "") or "").lower()
        school_l = str(data.get("school", "") or "").lower()
        higher_ed_tokens = ("ឆ្នាំទី", "year", "និស្សិត", "គរុនិស្សិត", "ក្រេឌីត", "credit", "tec", "វិទ្យាស្ថាន", "សាកលវិទ្យាល័យ", "មហាវិទ្យាល័យ", "university", "college")
        is_higher_ed_std = any(tok in grade_l or tok in school_l for tok in higher_ed_tokens)
        leader_role_std = "ប្រធានដេប៉ាតឺម៉ង់ / គណៈគ្រប់គ្រង" if is_higher_ed_std else "នាយក/នាយិកាសាលា"
        teacher_role_std = "ហត្ថលេខាគ្រូឧទ្ទេស" if is_higher_ed_std else "ហត្ថលេខាគ្រូបង្រៀន"

        sig_table = doc.add_table(rows=1, cols=2)
        sig_table.alignment = WD_TABLE_ALIGNMENT.CENTER

        sig_left = sig_table.cell(0, 0)
        p_sl = sig_left.paragraphs[0]
        p_sl.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sl.add_run(f"បានឃើញ និងឯកភាព\n{leader_role_std}\n\n\n\n\n").bold = True

        sig_right = sig_table.cell(0, 1)
        p_sr = sig_right.paragraphs[0]
        p_sr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sr.add_run(f"{data.get('dateStr', '')}\n{teacher_role_std}\n\n\n\n\n{data.get('teacher', '')}").bold = True

        # Appendix: Pre-Test & Post-Test on the page after signatures
        has_pre = bool(data.get("preTestQCM"))
        has_post = bool(data.get("postTestMCQ"))
        if has_pre or has_post:
            doc.add_page_break()
            p_app = doc.add_paragraph()
            p_app.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_app = p_app.add_run("ឯកសារឧបសម្ព័ន្ធ (Appendix)\nវិញ្ញាសាស្ទង់សមត្ថភាពមុនម៉ោង (Pre-Test) និងតេស្តវាស់ស្ទង់សមត្ថភាព (Post-Test)")
            r_app.bold = True
            r_app.font.size = Pt(13)
            doc.add_paragraph()

            if has_pre:
                _add_docx_pretest()
            if has_post:
                _add_docx_posttest()

    # Enforce 100% Khmer OS Siemreap Font across all Word elements
    apply_khmer_os_siemreap_to_all(doc)

    # Save to memory stream
    output_stream = io.BytesIO()
    doc.save(output_stream)
    output_stream.seek(0)

    filename = f"LessonPlan_{data.get('subject', 'Lesson')}_{data.get('grade', '')}.docx"
    return send_file(
        output_stream,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


@app.route("/api/create-desktop-shortcut", methods=["POST", "GET"])
def create_desktop_shortcut_api():
    try:
        ps_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "create_shortcut.ps1")
        if os.path.exists(ps_script):
            res = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_script], capture_output=True, text=True, timeout=10)
            if res.returncode == 0:
                return jsonify({"success": True, "message": "បានបង្កើត Shortcut លើ Desktop រួចរាល់ដោយជោគជ័យ!"})
            return jsonify({"success": False, "error": res.stderr or "Script returned error"}), 500
        return jsonify({"success": False, "error": "create_shortcut.ps1 not found"}), 404
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ==========================================
# 📊 DIGITAL QUIZ & STUDENT SUBMISSION API (MONGODB ATLAS + LOCAL CACHE)
# ==========================================
QUIZ_STORE_FILE = os.path.join(UPLOAD_FOLDER, "quiz_submissions.json")
QUIZ_META_FILE = os.path.join(UPLOAD_FOLDER, "published_quizzes.json")
_quiz_lock = threading.Lock()

DEFAULT_MONGO_URI = "mongodb+srv://baureykem_db_user:DJxuh4a0ectYb7er@acmart.9rzln4f.mongodb.net/?appName=acmart"
_mongo_db_instance = None

def _get_mongo_db():
    global _mongo_db_instance
    if _mongo_db_instance is not None:
        return _mongo_db_instance
    try:
        import pymongo
        uri = os.environ.get("MONGODB_URI", DEFAULT_MONGO_URI)
        client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=2500)
        _mongo_db_instance = client["alps_education"]
        return _mongo_db_instance
    except Exception:
        return None

def _load_quiz_data():
    with _quiz_lock:
        if os.path.exists(QUIZ_STORE_FILE):
            try:
                with open(QUIZ_STORE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

def _save_quiz_data(data):
    with _quiz_lock:
        try:
            os.makedirs(os.path.dirname(QUIZ_STORE_FILE), exist_ok=True)
            with open(QUIZ_STORE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False

def _load_published_quizzes():
    with _quiz_lock:
        if os.path.exists(QUIZ_META_FILE):
            try:
                with open(QUIZ_META_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

def _save_published_quizzes(data):
    with _quiz_lock:
        try:
            os.makedirs(os.path.dirname(QUIZ_META_FILE), exist_ok=True)
            with open(QUIZ_META_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False

def _cors_json_response(payload, status=200):
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return resp

@app.route("/api/quiz/save", methods=["POST", "OPTIONS"])
@app.route("/api/quiz/publish", methods=["POST", "OPTIONS"])
def api_quiz_save():
    if request.method == "OPTIONS":
        return _cors_json_response({}, 204)
    try:
        req_data = request.get_json(force=True, silent=True) or {}
        quiz_id = str(req_data.get("quizId") or "").strip()
        if not quiz_id:
            quiz_id = f"qz_{int(datetime.now().timestamp()*1000)}"

        quiz_record = {
            "quizId": quiz_id,
            "title": req_data.get("title") or "វិញ្ញាសាឌីជីថល",
            "subject": req_data.get("subject") or "ទូទៅ",
            "grade": req_data.get("grade") or "ទូទៅ",
            "teacher": req_data.get("teacher") or "លោកគ្រូ/អ្នកគ្រូ",
            "testType": req_data.get("testType") or "pre",
            "questions": req_data.get("questions") or [],
            "publishedAt": datetime.now().isoformat()
        }

        # 1. Save to MongoDB Atlas (if available)
        db = _get_mongo_db()
        if db is not None:
            try:
                db["quizzes"].replace_one({"quizId": quiz_id}, quiz_record, upsert=True)
            except Exception as e:
                print(f"[MongoDB Atlas Warning] Failed to save quiz: {e}")

        # 2. Save to local fallback cache
        all_meta = _load_published_quizzes()
        all_meta[quiz_id] = quiz_record
        _save_published_quizzes(all_meta)

        return _cors_json_response({
            "success": True,
            "quizId": quiz_id,
            "message": "បានផ្សព្វផ្សាយវិញ្ញាសាជោគជ័យ!",
            "url": f"/quiz.html?id={quiz_id}"
        })
    except Exception as e:
        return _cors_json_response({"success": False, "error": str(e)}, 500)

@app.route("/api/quiz/get", methods=["GET", "OPTIONS"])
def api_quiz_get():
    if request.method == "OPTIONS":
        return _cors_json_response({}, 204)
    try:
        quiz_id = str(request.args.get("id") or request.args.get("quizId") or request.args.get("pin") or "").strip()
        if not quiz_id:
            return _cors_json_response({"success": False, "error": "id parameter required"}, 400)

        # 1. Try MongoDB Atlas first
        db = _get_mongo_db()
        if db is not None:
            try:
                doc = db["quizzes"].find_one({"quizId": quiz_id}, {"_id": 0})
                if doc:
                    return _cors_json_response({"success": True, "quiz": doc, "source": "cloud"})
            except Exception as e:
                print(f"[MongoDB Atlas Warning] Failed to get quiz: {e}")

        # 2. Try local cache fallback
        all_meta = _load_published_quizzes()
        if quiz_id in all_meta:
            return _cors_json_response({"success": True, "quiz": all_meta[quiz_id], "source": "local"})

        return _cors_json_response({"success": False, "error": f"Quiz not found for ID: {quiz_id}"}, 404)
    except Exception as e:
        return _cors_json_response({"success": False, "error": str(e)}, 500)

@app.route("/api/quiz/submit", methods=["POST", "OPTIONS"])
def api_quiz_submit():
    if request.method == "OPTIONS":
        return _cors_json_response({}, 204)
    try:
        req_data = request.get_json(force=True, silent=True) or {}
        quiz_id = str(req_data.get("quizId") or "").strip()
        student_name = str(req_data.get("studentName") or "").strip()
        student_group = str(req_data.get("studentGroup") or "").strip()
        score = req_data.get("score", 0)
        total_questions = req_data.get("totalQuestions", 10)
        percentage = req_data.get("percentage", 0)
        submitted_at = req_data.get("submittedAt") or datetime.now().isoformat()
        answers = req_data.get("answers", {})

        if not quiz_id:
            return _cors_json_response({"success": False, "error": "quizId is required"}, 400)
        if not student_name:
            return _cors_json_response({"success": False, "error": "studentName is required"}, 400)

        submission = {
            "id": f"sub_{int(datetime.now().timestamp()*1000)}_{random.randint(100, 999)}",
            "quizId": quiz_id,
            "studentName": student_name,
            "studentGroup": student_group,
            "score": score,
            "totalQuestions": total_questions,
            "percentage": percentage,
            "submittedAt": submitted_at,
            "answers": answers
        }

        # 1. Save to MongoDB Atlas (if available)
        db = _get_mongo_db()
        if db is not None:
            try:
                # Upsert by quizId + studentName (case-insensitive)
                db["submissions"].replace_one(
                    {"quizId": quiz_id, "studentName": student_name},
                    submission,
                    upsert=True
                )
            except Exception as e:
                print(f"[MongoDB Atlas Warning] Failed to submit score: {e}")

        # 2. Save to local fallback cache
        all_quizzes = _load_quiz_data()
        submissions = all_quizzes.get(quiz_id, [])

        existing_idx = next((i for i, s in enumerate(submissions) if s.get("studentName", "").strip().lower() == student_name.lower()), -1)
        if existing_idx >= 0:
            submissions[existing_idx] = submission
        else:
            submissions.append(submission)

        all_quizzes[quiz_id] = submissions
        _save_quiz_data(all_quizzes)

        return _cors_json_response({
            "success": True,
            "message": "បានរក្សាទុកលទ្ធផលជោគជ័យ!",
            "quizId": quiz_id,
            "submission": submission,
            "totalCount": len(submissions)
        })
    except Exception as e:
        return _cors_json_response({"success": False, "error": str(e)}, 500)

@app.route("/api/quiz/results", methods=["GET", "OPTIONS"])
def api_quiz_results():
    if request.method == "OPTIONS":
        return _cors_json_response({}, 204)
    try:
        quiz_id = str(request.args.get("quizId") or request.args.get("id") or "").strip()

        # 1. Try MongoDB Atlas first
        db = _get_mongo_db()
        if db is not None and quiz_id:
            try:
                cursor = db["submissions"].find({"quizId": quiz_id}, {"_id": 0}).sort("submittedAt", -1)
                remote_subs = list(cursor)
                if remote_subs:
                    return _cors_json_response({
                        "success": True,
                        "quizId": quiz_id,
                        "count": len(remote_subs),
                        "submissions": remote_subs,
                        "source": "cloud"
                    })
            except Exception as e:
                print(f"[MongoDB Atlas Warning] Failed to fetch submissions: {e}")

        # 2. Fallback to local cache
        all_quizzes = _load_quiz_data()
        if quiz_id:
            submissions = all_quizzes.get(quiz_id, [])
            return _cors_json_response({
                "success": True,
                "quizId": quiz_id,
                "count": len(submissions),
                "submissions": submissions,
                "source": "local"
            })
        else:
            return _cors_json_response({
                "success": True,
                "quizCount": len(all_quizzes),
                "quizzes": all_quizzes
            })
    except Exception as e:
        return _cors_json_response({"success": False, "error": str(e)}, 500)

@app.route("/api/quiz/clear", methods=["POST", "OPTIONS"])
def api_quiz_clear():
    if request.method == "OPTIONS":
        return _cors_json_response({}, 204)
    try:
        req_data = request.get_json(force=True, silent=True) or {}
        quiz_id = str(req_data.get("quizId") or "").strip()

        # 1. Clear from MongoDB Atlas
        db = _get_mongo_db()
        if db is not None:
            try:
                if quiz_id:
                    db["submissions"].delete_many({"quizId": quiz_id})
                else:
                    db["submissions"].delete_many({})
            except Exception as e:
                print(f"[MongoDB Atlas Warning] Failed to clear submissions: {e}")

        # 2. Clear from local cache
        all_quizzes = _load_quiz_data()
        if quiz_id and quiz_id in all_quizzes:
            del all_quizzes[quiz_id]
            _save_quiz_data(all_quizzes)
            return _cors_json_response({"success": True, "message": f"បានសម្អាតពិន្ទុសម្រាប់ Quiz ID: {quiz_id}"})
        elif not quiz_id:
            all_quizzes = {}
            _save_quiz_data(all_quizzes)
            return _cors_json_response({"success": True, "message": "បានសម្អាតទិន្នន័យ Quiz ទាំងអស់"})
        return _cors_json_response({"success": True, "message": "គ្មានទិន្នន័យត្រូវសម្អាត"})
    except Exception as e:
        return _cors_json_response({"success": False, "error": str(e)}, 500)


# Vercel Serverless Dispatcher
@app.route("/api/index", methods=["GET", "POST", "OPTIONS"])
@app.route("/api", methods=["GET", "POST", "OPTIONS"])
def vercel_entry_dispatch():
    if request.method == "OPTIONS":
        return "", 204

    v_path = request.args.get("__vercel_path") or request.args.get("match") or "health"
    v_clean = v_path.strip("/")
    endpoint_path = f"/api/{v_clean}"

    # Try matching via Flask's URL adapter
    adapter = app.url_map.bind_to_environ(request.environ)
    try:
        endpoint, values = adapter.match(endpoint_path, method=request.method)
        return app.view_functions[endpoint](**values)
    except Exception:
        pass

    # Direct fallback routing
    if v_clean in ["health", ""]:
        return health_check()
    elif v_clean == "license/info":
        return get_license_info()
    elif v_clean == "license/activate":
        return activate_license()
    elif v_clean == "export/docx":
        return export_docx()
    elif v_clean == "create-desktop-shortcut":
        return create_desktop_shortcut_api()
    elif v_clean in ["upload/lesson", "upload/template", "upload/parse"]:
        return upload_and_parse_file()
    elif v_clean in ["generate/test", "generate_test"]:
        return generate_single_test_api()
    elif v_clean == "generate":
        return generate_lesson_plan()
    elif v_clean == "system/version":
        return get_system_version()
    elif v_clean == "system/check_update":
        return check_system_update()
    elif v_clean == "tts/khmer":
        return tts_khmer_route()
    elif v_clean == "key/get":
        return api_get_user_key()
    elif v_clean == "key/save":
        return api_save_user_key()
    elif v_clean == "key/clear":
        return api_clear_user_key()
    elif v_clean in ["quiz/save", "quiz/publish"]:
        return api_quiz_save()
    elif v_clean == "quiz/get":
        return api_quiz_get()
    elif v_clean == "quiz/submit":
        return api_quiz_submit()
    elif v_clean == "quiz/results":
        return api_quiz_results()
    elif v_clean == "quiz/clear":
        return api_quiz_clear()

    return jsonify({"error": f"Endpoint /{v_clean} not found"}), 404


@app.route("/", methods=["GET"])
def serve_root():
    target_dir = "public" if os.path.exists("public/index.html") else "."
    resp = send_from_directory(target_dir, "index.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.route("/<path:filename>", methods=["GET"])
def serve_static_files(filename):
    if os.path.exists(os.path.join("public", filename)):
        resp = send_from_directory("public", filename)
    elif os.path.exists(filename):
        resp = send_from_directory(".", filename)
    else:
        target_dir = "public" if os.path.exists("public/index.html") else "."
        resp = send_from_directory(target_dir, "index.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8765))
    print(f"🚀 AI Lesson Plan Studio running on http://127.0.0.1:{port}")
    
    # Auto-open browser in 0.8s
    def _open_ui():
        time_to_wait = 0.8
        try:
            import time
            time.sleep(time_to_wait)
            webbrowser.open(f"http://127.0.0.1:{port}")
        except Exception:
            pass

    threading.Thread(target=_open_ui, daemon=True).start()
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
