import streamlit as st
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
from PyPDF2 import PdfReader
from docx import Document
from langchain_text_splitters import CharacterTextSplitter
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_community.vectorstores import FAISS
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv

def extract_pdf_content(pdf_file):
    """Extract text content from a PDF file - returns full text."""
    pdf_reader = PdfReader(pdf_file)
    text = ""
    for page in pdf_reader.pages:
        text += page.extract_text()
    return text


def extract_pdf_content_pagewise(pdf_file):
    """Extract text content from a PDF file - returns dict with page-wise content."""
    pdf_reader = PdfReader(pdf_file)
    pages_content = {}
    for idx, page in enumerate(pdf_reader.pages, 1):
        pages_content[f"Page {idx}"] = page.extract_text()
    return pages_content


def extract_word_content(word_file):
    """Extract text content from a Word document."""
    doc = Document(word_file)
    text = ""
    for para in doc.paragraphs:
        text += para.text + "\n"
    return text


def display_content(file_name, content):
    """Display extracted content with export option."""
    st.subheader(f"📄 {file_name}")

    col1, col2 = st.columns([4, 1])
    with col2:
        st.download_button(
            label="📥 Download as TXT",
            data=content,
            file_name=f"{file_name.split('.')[0]}_extracted.txt",
            mime="text/plain",
            key=f"download_{file_name}"
        )

    st.text_area(
        "Content:",
        value=content,
        height=400,
        disabled=True,
        key=f"content_{file_name}"
    )
    st.divider()


def display_content_pagewise(file_name, pages_content):
    """Display extracted content page-by-page with export option."""
    st.subheader(f"📄 {file_name}")

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        selected_page = st.selectbox(
            "Select Page:",
            list(pages_content.keys()),
            key=f"page_{file_name}"
        )

    with col2:
        export_format = st.selectbox(
            "Export as:",
            ["TXT", "PDF"],
            key=f"format_{file_name}"
        )

    with col3:
        if st.button("Download", key=f"btn_{file_name}"):
            if export_format == "TXT":
                all_content = "\n\n".join(
                    [f"--- {page} ---\n{content}"
                     for page, content in pages_content.items()]
                )
                st.download_button(
                    label="Download as TXT",
                    data=all_content,
                    file_name=f"{file_name.split('.')[0]}_extracted.txt",
                    mime="text/plain",
                    key=f"download_{file_name}"
                )
            elif export_format == "PDF":
                st.info("PDF export requires additional setup. Use TXT for now.")

    st.divider()

    if selected_page in pages_content:
        page_content = pages_content[selected_page]
        st.text(f"**{selected_page}** ({len(page_content)} characters)")
        st.text_area(
            "Content:",
            value=page_content,
            height=400,
            disabled=True,
            key=f"content_{file_name}_{selected_page}"
        )


def process_pdf(pdf_files):
    st.header("Ask your PDF 💬")
    for pdf_file in pdf_files:
        pdf_reader = PdfReader(pdf_file)
        text = ""
        for page in pdf_reader.pages:
            text += page.extract_text()
        text_splitter = CharacterTextSplitter(
            separator="\n",
            chunk_size=1000,
            chunk_overlap=200,
            length_function=len
        )
        chunks = text_splitter.split_text(text)
        embeddings = OpenAIEmbeddings()
        knowledge_base = FAISS.from_texts(chunks, embeddings)
        user_question = st.text_input("Ask a question about your PDF:")
        if user_question:
            docs = knowledge_base.similarity_search(user_question)
            llm = ChatOpenAI(model="gpt-3.5-turbo", temperature=0)

            prompt = ChatPromptTemplate.from_template(
                "Answer the following question based on the provided context:\n\n"
                "Context: {context}\n\n"
                "Question: {question}\n\n"
                "Answer:"
            )

            chain = prompt | llm | StrOutputParser()
            context = "\n".join([doc.page_content for doc in docs])
            response = chain.invoke({"context": context, "question": user_question})
            st.write(response)


def process_csv(csv_files):
    load_dotenv()
    st.header("View & Analyze CSV")
    for csv_file in csv_files:
        try:
            df = pd.read_csv(csv_file)
            st.subheader(f"📊 {csv_file.name}")
            st.dataframe(df, use_container_width=True)

            col1, col2 = st.columns(2)
            with col1:
                st.write("**Shape:**", df.shape)
            with col2:
                st.write("**Columns:**", ", ".join(df.columns))

        except Exception as e:
            st.error(f"Error reading {csv_file.name}: {str(e)}")


def main():
    st.set_page_config(page_title="Ask your PDF or CSV")
    st.sidebar.title("Select File Type")
    file_type = st.sidebar.selectbox("Select file type", ("PDF", "CSV", "View Content"))

    if file_type == "PDF":
        pdf_files = st.file_uploader(
            "Upload your PDF files", type="pdf", accept_multiple_files=True)
        if pdf_files:
            process_pdf(pdf_files)

    elif file_type == "CSV":
        csv_files = st.file_uploader(
            "Upload your CSV files", type="csv", accept_multiple_files=True)
        if csv_files:
            process_csv(csv_files)

    elif file_type == "View Content":
        st.header("Extract & Display File Content 📋")
        uploaded_files = st.file_uploader(
            "Upload PDF or Word files", type=["pdf", "docx"], accept_multiple_files=True)
        if uploaded_files:
            for file in uploaded_files:
                try:
                    if file.name.endswith(".pdf"):
                        pages_content = extract_pdf_content_pagewise(file)
                        display_content_pagewise(file.name, pages_content)
                    elif file.name.endswith(".docx"):
                        content = extract_word_content(file)
                        display_content(file.name, content)
                    else:
                        st.warning(f"Unsupported file type: {file.name}")
                        continue
                except Exception as e:
                    st.error(f"Error processing {file.name}: {str(e)}")


if __name__ == "__main__":
    main()
