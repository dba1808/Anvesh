FIGURE_ANALYSIS_PROMPT = """
Analyze the following academic figure based on its caption and surrounding text context.
Extract the key message, identify the type of figure (e.g., bar chart, flow diagram, micrograph), and explain its significance to the research.

Caption: {caption}
Context: {text_context}

Respond ONLY with a valid JSON object in the following format:
{{
    "type": "figure type",
    "key_message": "main takeaway",
    "significance": "why this matters",
    "variables": ["var1", "var2"]
}}
"""

SYNOPSIS_PROMPT = """
Read the following extracted text from an academic paper and provide a structured synopsis.

Text: {text}

Respond ONLY with a valid JSON object in the following format:
{{
    "summary": "a 3-sentence high-level summary",
    "methodology": "brief description of methods",
    "key_findings": ["finding 1", "finding 2"],
    "limitations": ["limitation 1"]
}}
"""
