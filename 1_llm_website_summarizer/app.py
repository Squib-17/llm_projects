"""
Website Summarizer - Gradio UI
Author: Saquib

A clean, local-first web app for summarizing websites using LLMs.
Supports OpenAI (paid) and Ollama (free, local).
"""

import os
import gradio as gr
from dotenv import load_dotenv
from scraper import fetch_website_contents

# Load environment variables
load_dotenv(override=True)

# =============================================================================
# System Prompt (shared across providers)
# =============================================================================

SYSTEM_PROMPT = """You are an expert content analyst specializing in extracting and summarizing key information from websites.

## Your Task
Analyze the provided website content and create a clear, structured summary that captures the essential information.

## Guidelines
### DO:
- Start with a one-sentence overview of what the website/company/organization is about
- Identify and highlight the main purpose or value proposition
- Extract key facts, statistics, or data points if present
- Include any news, announcements, or updates if available
- Note any products, services, or offerings mentioned
- Mention notable features or differentiators
- Use clear, concise language

### DON'T:
- Include navigation elements (Home, About, Contact, etc.)
- Mention cookie notices, privacy policies, or legal disclaimers
- Include repetitive promotional language
- Add information not present in the source content
- Use filler phrases like "This website contains..." or "The content shows..."
- Include broken text fragments or garbled content

## Output Format
- Use Markdown formatting
- Start with a brief overview (1-2 sentences)
- Use bullet points for key information
- Group related information under clear headings if needed
- Keep the summary concise (aim for 150-300 words unless content warrants more)

## Handling Poor Content
If the content appears to be:
- Mostly navigation/UI elements: State that the page appears to be dynamic and summarize what little content is available
- An error page: Indicate this clearly
- Not in English: Attempt to summarize and note the language
- Incomplete or garbled: Note this and extract what meaning you can
"""

# =============================================================================
# Model Configurations
# =============================================================================

OPENAI_MODELS = [
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-4-turbo",
    "gpt-3.5-turbo",
]

# Common Ollama models - users can type custom ones
OLLAMA_MODELS = [
    "llama3.2",
    "llama3.1",
    "mistral",
    "mixtral",
    "gemma2",
    "qwen2.5",
    "phi3",
    "deepseek-r1:8b",
    "gemma3:270m",
]


# =============================================================================
# Provider Functions
# =============================================================================

def summarize_with_openai(url: str, model: str, max_chars: int) -> str:
    """Summarize using OpenAI API (streaming)."""
    from openai import OpenAI, APIError, AuthenticationError, NotFoundError, RateLimitError
    
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError(
            "OpenAI API key not found. Please set OPENAI_API_KEY in your .env file.\n"
            "Get your key at: https://platform.openai.com/api-keys"
        )
    
    client = OpenAI(api_key=api_key)
    content = fetch_website_contents(url, max_chars=max_chars)
    
    if content.startswith("Error"):
        yield content
        return
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Please summarize this website:\n\nURL: {url}\n\nContent:\n{content}"}
    ]
    
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.3,
            max_tokens=1000,
            stream=True
        )
        
        full_response = ""
        for chunk in response:
            if chunk.choices[0].delta.content:
                full_response += chunk.choices[0].delta.content
                yield full_response
                
    except NotFoundError:
        available = ", ".join(OPENAI_MODELS[:4])
        raise ValueError(
            f"Model '{model}' not found.\n\n"
            f"Available models: {available}, etc.\n\n"
            "Select a model from the dropdown or check OpenAI's model list."
        )
    except AuthenticationError:
        raise ValueError(
            "Invalid API key. Please check your OPENAI_API_KEY in .env file.\n"
            "Get a valid key at: https://platform.openai.com/api-keys"
        )
    except RateLimitError:
        raise ValueError(
            "Rate limit exceeded. Please wait a moment and try again.\n"
            "Or check your OpenAI usage limits at: https://platform.openai.com/usage"
        )
    except APIError as e:
        raise ValueError(f"OpenAI API error: {e.message}")


def summarize_with_ollama(url: str, model: str, max_chars: int) -> str:
    """Summarize using Ollama (local, streaming)."""
    import ollama
    
    # Check if Ollama is running
    try:
        ollama.list()
    except Exception:
        raise ConnectionError(
            "Could not connect to Ollama. Make sure Ollama is running.\n"
            "Install: https://ollama.com/download\n"
            "Then run: ollama serve"
        )
    
    content = fetch_website_contents(url, max_chars=max_chars)
    
    if content.startswith("Error"):
        yield content
        return
    
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Please summarize this website:\n\nURL: {url}\n\nContent:\n{content}"}
    ]
    
    try:
        response = ollama.chat(
            model=model,
            messages=messages,
            stream=True
        )
        
        full_response = ""
        for chunk in response:
            if chunk.get("message", {}).get("content"):
                full_response += chunk["message"]["content"]
                yield full_response
                
    except ollama.ResponseError as e:
        if "not found" in str(e).lower():
            raise ValueError(
                f"Model '{model}' not found. Pull it first with:\n"
                f"  ollama pull {model}"
            )
        raise


# =============================================================================
# Main Summarize Function
# =============================================================================

def summarize_website(url: str, provider: str, model: str, max_chars: int):
    """
    Main function to summarize a website.
    
    Args:
        url: Website URL to summarize
        provider: "OpenAI" or "Ollama"
        model: Model name to use
        max_chars: Maximum characters to scrape
    
    Yields:
        Streaming response chunks
    """
    # Validate URL
    url = url.strip()
    if not url:
        yield "Please enter a URL."
        return
    
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    
    # Security: Block local/private URLs
    from urllib.parse import urlparse
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    
    blocked_hosts = ["localhost", "127.0.0.1", "0.0.0.0"]
    private_prefixes = ["192.168.", "10.", "172.16.", "172.17.", "172.18.", 
                        "172.19.", "172.20.", "172.21.", "172.22.", "172.23.",
                        "172.24.", "172.25.", "172.26.", "172.27.", "172.28.",
                        "172.29.", "172.30.", "172.31."]
    
    if hostname in blocked_hosts or any(hostname.startswith(p) for p in private_prefixes):
        yield "Error: Cannot scrape local or private network addresses."
        return
    
    yield "Fetching and analyzing website..."
    
    try:
        if provider == "OpenAI":
            yield from summarize_with_openai(url, model, max_chars)
        else:  # Ollama
            yield from summarize_with_ollama(url, model, max_chars)
    except Exception as e:
        yield f"Error: {str(e)}"


def update_model_choices(provider: str):
    """Update model dropdown based on selected provider."""
    if provider == "OpenAI":
        return gr.update(choices=OPENAI_MODELS, value=OPENAI_MODELS[0])
    else:
        return gr.update(choices=OLLAMA_MODELS, value=OLLAMA_MODELS[0])


# =============================================================================
# Gradio UI
# =============================================================================

def create_app():
    """Create and configure the Gradio app."""
    
    with gr.Blocks(
        title="Website Summarizer",
        theme=gr.themes.Soft(),
        css="""
            .main-header { text-align: center; margin-bottom: 1rem; }
            .info-box { background: #f0f9ff; padding: 1rem; border-radius: 8px; margin-bottom: 1rem; }
        """
    ) as app:
        
        # Header
        gr.Markdown(
            """
            # Website Summarizer
            
            Paste any URL and get an AI-powered summary of the website content.
            
            **Providers:** OpenAI (paid, requires API key) | Ollama (free, runs locally)
            """,
            elem_classes="main-header"
        )
        
        with gr.Row():
            # Left column: Inputs
            with gr.Column(scale=1):
                url_input = gr.Textbox(
                    label="Website URL",
                    placeholder="https://example.com",
                    lines=1,
                    max_lines=1,
                )
                
                with gr.Row():
                    provider_dropdown = gr.Dropdown(
                        choices=["OpenAI", "Ollama"],
                        value="OpenAI",
                        label="Provider",
                        scale=1,
                    )
                    model_dropdown = gr.Dropdown(
                        choices=OPENAI_MODELS,
                        value=OPENAI_MODELS[0],
                        label="Model",
                        allow_custom_value=True,  # Allow typing custom Ollama models
                        scale=2,
                    )
                
                max_chars_slider = gr.Slider(
                    minimum=1000,
                    maximum=15000,
                    value=5000,
                    step=1000,
                    label="Max Content Length (characters)",
                    info="Higher = more context but slower and more expensive"
                )
                
                summarize_btn = gr.Button("Summarize", variant="primary", size="lg")
                
                # Info box
                gr.Markdown(
                    """
                    ### Quick Setup
                    
                    **OpenAI:** Add your API key to `.env`:
                    ```
                    OPENAI_API_KEY=sk-proj-...
                    ```
                    
                    **Ollama:** [Install Ollama](https://ollama.com), then:
                    ```bash
                    ollama pull llama3.2
                    ollama serve
                    ```
                    """,
                    elem_classes="info-box"
                )
            
            # Right column: Output
            with gr.Column(scale=2):
                output = gr.Markdown(
                    label="Summary",
                    value="*Enter a URL and click Summarize to get started.*",
                )
        
        # Event handlers
        provider_dropdown.change(
            fn=update_model_choices,
            inputs=[provider_dropdown],
            outputs=[model_dropdown],
        )
        
        summarize_btn.click(
            fn=summarize_website,
            inputs=[url_input, provider_dropdown, model_dropdown, max_chars_slider],
            outputs=[output],
        )
        
        # Also trigger on Enter key in URL input
        url_input.submit(
            fn=summarize_website,
            inputs=[url_input, provider_dropdown, model_dropdown, max_chars_slider],
            outputs=[output],
        )
    
    return app


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    app = create_app()
    app.launch(
        server_name="127.0.0.1",  # Local only - not exposed to network
        server_port=7860,
        share=False,  # Never create public URL
        show_error=True,
    )
