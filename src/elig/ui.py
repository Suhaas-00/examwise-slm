"""Gradio UI: python -m elig.ui --gguf models/gguf/model.gguf"""
import argparse
from .common import load_spec
from .runtime import LlamaCppModel, Pipeline, connect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gguf', required=True); ap.add_argument('--spec-dir', default='spec')
    ap.add_argument('--db', default='data/records.db'); ap.add_argument('--audit', default='reports/audit.jsonl')
    a = ap.parse_args()
    import gradio as gr
    pipe = Pipeline(LlamaCppModel(a.gguf), load_spec(a.spec_dir), connect(a.db), a.audit)

    def ask(q):
        r = pipe.answer(q)
        return r['text'], {k: v for k, v in r.items() if k != 'text'}
    gr.Interface(fn=ask, inputs=gr.Textbox(label='Your question'),
                 outputs=[gr.Textbox(label='Answer (from the local SLM)'), gr.JSON(label='Details')],
                 title='Exam Eligibility Checker (offline)').launch()


if __name__ == '__main__':
    main()
