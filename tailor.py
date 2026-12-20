import io
import os
import httpx2
from fastapi.staticfiles import StaticFiles
from docx import Document
from dotenv import load_dotenv
from fastapi import FastAPI, Form
from fastapi.responses import FileResponse, StreamingResponse
from google import genai
from pydantic import BaseModel
from datetime import datetime
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

app = FastAPI()

app.mount("/memes", StaticFiles(directory="memes"), name="memes")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)
class TailoredContent(BaseModel):
    summary: str
    bullet_1: str
    bullet_2: str
    bullet_3: str
    SKILL_1: str
    SKILL_2: str
    SKILL_3: str
    SKILL_4: str

def generate_tailored_text(jd_text: str, master_facts: str) -> TailoredContent:
    client = genai.Client()
    prompt = f"""
    You are an expert ATS resume writer specializing in AML, KYC, Fraud Operations, and Financial Crime Compliance.
    Rewrite the resume fields to align with the Job Description.

    STRICT RULES:
    - Use ONLY real skills, tools, metrics, and experience found in MASTER_FACTS. Never invent experience or metrics.
    - Keep 'summary' between 45 and 55 words, positioning the candidate around the target role's core domain.
    - Rewrite bullet_1, bullet_2, and bullet_3 under 24 words each, starting with a strong action verb and preserving real metrics (e.g., 25+ daily alerts, 98%+ quality SLA).
    - Format SKILL_1, SKILL_2, SKILL_3, and SKILL_4 as 4 distinct skill categories covering all relevant required skills from the Job Description that match MASTER_FACTS (e.g., "AML & KYC Compliance: Transaction Monitoring, CDD/EDD, UBO Unwrapping, SAR/STR Drafting").
    - Mirror exact ATS keywords and phrasing from the Job Description wherever truthful.

    JOB DESCRIPTION:
    {jd_text}

    MASTER FACTS:
    {master_facts}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": TailoredContent,
            "temperature": 0.2,
        },
    )
    return TailoredContent.model_validate_json(response.text)

def replace_placeholders(doc: Document, replacements: dict[str, str]) -> None:

    for p in doc.paragraphs:
        for key, val in replacements.items():
            if key in p.text:
                for run in p.runs:
                    if key in run.text:
                        run.text = run.text.replace(key, val)

@app.get("/")
async def serve_frontend():
    return FileResponse("index.html")

@app.post("/download")
async def download_resume(
    jd: str = Form(...)
):
    doc = Document("resume_template.docx")
   
    full_resume_text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
   
    tailored = generate_tailored_text(jd, full_resume_text)
   
    mapping = {
           "{{SUMMARY}}": tailored.summary,
           "{{BULLET_1}}": tailored.bullet_1,
           "{{BULLET_2}}": tailored.bullet_2,
           "{{BULLET_3}}": tailored.bullet_3,
           "{{SKILL_1}}": tailored.SKILL_1,
           "{{SKILL_2}}": tailored.SKILL_2,
           "{{SKILL_3}}": tailored.SKILL_3,
           "{{SKILL_4}}": tailored.SKILL_4
       }
    replace_placeholders(doc, mapping)
   
    output_buffer = io.BytesIO()
    doc.save(output_buffer) 
    output_buffer.seek(0)
    return StreamingResponse(
        output_buffer,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": "attachment; filename=tailored_resume.docx"
        }
    )


@app.post("/generate")
async def generate_resume(
    jd: str = Form(...),
    jd_jobtitle: str = Form("Tailored Resume"),
    jd_joburl: str = Form("")

):

    doc = Document("resume_template.docx")

    # 2. Extract your existing skills & experience from the file
    full_resume_text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())

    # 3. Generate tailored summary & bullets using Gemini
    tailored = generate_tailored_text(jd, full_resume_text)

    # 4. Replace placeholders inside a copy in RAM (never modifies your original file)
    mapping = {
        "{{SUMMARY}}": tailored.summary,
        "{{BULLET_1}}": tailored.bullet_1,
        "{{BULLET_2}}": tailored.bullet_2,
        "{{BULLET_3}}": tailored.bullet_3,
        "{{SKILL_1}}": tailored.SKILL_1,
        "{{SKILL_2}}": tailored.SKILL_2,
        "{{SKILL_3}}": tailored.SKILL_3,
        "{{SKILL_4}}": tailored.SKILL_4
    }
    replace_placeholders(doc, mapping)

    # 5. Send the tailored .docx straight to your browser's Downloads folder
    output_buffer = io.BytesIO()
    doc.save(output_buffer) 
    output_buffer.seek(0)

    safe_name = "".join(c if c.isalnum() or c in " _-" else "" for c in jd_jobtitle).strip().replace(" ", "_")[:50] or "Tailored_Resume"
    caption_text = f"📌 {jd_jobtitle}\n🔗 {jd_joburl}" if jd_joburl else f"📌 {jd_jobtitle}"

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"Tailored_Resume_{timestamp}.docx"

    telegram_url=f"https://api.telegram.org/bot{os.getenv("TELEGRAM_TOKEN")}/sendDocument"
    async with httpx2.AsyncClient(timeout=60.0) as client:
        response = await client.post(
              telegram_url,
            data={
                "chat_id": os.getenv("TELEGRAM_CHAT_ID"),
                "caption": caption_text
            },
            files={
                "document": (
                    f"{safe_name}.docx",
                    output_buffer,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
            }
        )
        response.raise_for_status()

    output_buffer.seek(0)
    return StreamingResponse(
    output_buffer,
    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    headers={"Content-Disposition": f"attachment; filename={filename}"}
)
