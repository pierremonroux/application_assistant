# Resume Builder

A local Flask app for generating tailored resumes, cover letters, and application answers from editable profile data.

This public version ships with a fictional sample profile only. Replace the sample data with your own information locally.

## Features

- Generate a PDF resume from a LaTeX template.
- Select a fixed number of projects for each resume.
- Edit coursework, concentration, programming skills, and libraries from the UI.
- Store recent generated resumes locally.
- Use OpenAI or Anthropic models to recommend projects, draft cover letters, and answer application questions.

## Privacy

Generated resumes, cover letters, API keys, and edited local history can contain personal data. The repository is configured to ignore generated history files:

- `resume_history/`
- `resume_history.json`
- `.env`

Before publishing your own fork, run:

```bash
rg -n "your-name|your-email|your-phone|your-address|api_key|OPENAI|ANTHROPIC" .
```

## Requirements

- Python 3.10+
- `pdflatex` available on your machine for PDF generation

Install Python dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Run locally:

```bash
python3 app.py
```

Open:

```text
http://127.0.0.1:5001
```

## Customize

Most starter data lives in these files:

- `default_resume.tex`: base resume template
- `projects.json`: project catalog
- `cl_prompts.json`: cover letter prompts
- `cl_templates.json`: cover letter templates
- `cl_models.json`: model list

The UI also lets you edit projects, experiences, prompts, and the base resume template.

## GitHub Setup

After reviewing the files for personal data:

```bash
git init
git add .
git commit -m "Initial public resume builder"
```

Then create an empty GitHub repository and push:

```bash
git remote add origin git@github.com:YOUR_USERNAME/YOUR_REPO.git
git branch -M main
git push -u origin main
```
