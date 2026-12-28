import os
import pandas as pd
import requests
import streamlit as st
from io import BytesIO

# NVIDIA API Configuration
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")
NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

# Translating Tool using NVIDIA Nemotron


def translate_text_with_nvidia(text, target_language):
    """
    Translates a single text string to target language using NVIDIA Nemotron.
    """
    if not text or not str(text).strip():
        return text

    try:
        headers = {
            "Authorization": f"Bearer {NVIDIA_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

        payload = {
            "model": NVIDIA_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": f"You are a professional translator. Translate the following text to {target_language}. Return only the translated text, no explanations, no quotes, no markdown formatting."
                },
                {
                    "role": "user",
                    "content": str(text)
                }
            ],
            "temperature": 0.3,
            "max_tokens": 1000,
            "stream": False
        }

        response = requests.post(NVIDIA_API_URL, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            result = response.json()
            return result["choices"][0]["message"]["content"].strip()
        else:
            st.warning(f"NVIDIA API error ({response.status_code}): {response.text[:100]}")
            return str(text)

    except Exception as e:
        st.warning(f"Translation error for text: {str(e)[:100]}")
        return str(text)


def translate_xlsx_with_nvidia(df, target_languages):
    """
    Translates a DataFrame to multiple target languages using NVIDIA Nemotron.
    """
    translations = {}

    for target_language in target_languages:
        translated_df = df.copy()
        for col in translated_df.columns:
            translated_df[col] = translated_df[col].apply(
                lambda x: translate_text_with_nvidia(x, target_language) if pd.notnull(x) else ""
            )
        translations[target_language] = translated_df

    return translations


def process_xlsx(file, target_languages):
    """
    Processes an Excel file, translates it using NVIDIA, and outputs the translated data.
    """
    try:
        df = pd.read_excel(file)
    except Exception as e:
        st.error(f"Error processing file: {str(e)}")
        return None

    if not NVIDIA_API_KEY:
        st.error("NVIDIA_API_KEY not configured. Please set it in environment variables or Streamlit secrets.")
        return None

    translations = translate_xlsx_with_nvidia(df, target_languages)

    # Display and combine translations
    combined_translations = []
    for target_language, translated_df in translations.items():
        st.write(f"Translated File ({target_language.upper()})")
        st.dataframe(translated_df)

        # Combine original and translated data
        combined_df = pd.concat(
            [df.add_prefix('Original_'), translated_df.add_prefix(
                f'Translated_{target_language}_')],
            axis=1
        )
        combined_translations.append(combined_df)

    return combined_translations


def export_to_excel(combined_translations):
    """
    Exports the translated DataFrame to an Excel file.
    """
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        for i, combined_df in enumerate(combined_translations):
            combined_df.to_excel(writer, index=False, sheet_name=f'File_{i+1}')
    output.seek(0)
    return output


# Streamlit App
st.title("Excel Translation Tool Using NVIDIA Nemotron")
st.write("Upload an Excel file to translate its content into multiple languages using NVIDIA Nemotron LLM.")

# NVIDIA API Key Input
nvidia_key = st.text_input(
    "NVIDIA API Key",
    type="password",
    value=NVIDIA_API_KEY if NVIDIA_API_KEY else "",
    help="Get your API key from https://build.nvidia.com/"
)

if nvidia_key:
    os.environ["NVIDIA_API_KEY"] = nvidia_key

# File Upload
uploaded_file = st.file_uploader("Upload your Excel file", type=["xlsx"])

# Target Language Selection
target_languages = st.multiselect(
    "Select Target Languages",
    options=["de", "fr", "es", "it", "zh", "ja", "pl"],
    default=["de"]
)

if uploaded_file and target_languages:
    if not nvidia_key and not NVIDIA_API_KEY:
        st.error("Please enter your NVIDIA API key above to proceed.")
    else:
        st.write("Processing the uploaded file...")
        try:
            combined_translations = process_xlsx(uploaded_file, target_languages)

            if combined_translations is not None:
                st.success("Translation completed!")

                # Export translated data as Excel file
                output_excel = export_to_excel(combined_translations)
                st.download_button(
                    label="Download Translated Excel File",
                    data=output_excel,
                    file_name="V118_24_Translated_05-12-2025.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
        except Exception as e:
            st.error(f"Translation error: {str(e)}")
            st.info("Tip: Try with fewer rows or fewer target languages to avoid API rate limits.")
