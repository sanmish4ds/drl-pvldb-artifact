"""Size the exact serialized prompt, not a CPython object header.
cl100k/o200k counts are EXACT for that named encoder, not for Qwen. For Qwen pass
its pinned tokenizer's .encode through tokenizer_stats; never label proxy tokens exact.
"""
import hashlib
import json
import tiktoken

def serialize_context(tables: dict[str,list[str]]) -> str:
    return '\n'.join(f"{t}({', '.join(cols)})" for t,cols in sorted(tables.items()))

def context_stats(text: str, encoding='o200k_base') -> dict:
    return {**tokenizer_stats(text,tiktoken.get_encoding(encoding).encode,encoding),
            'sha256_utf8':hashlib.sha256(text.encode('utf-8')).hexdigest()}

def tokenizer_stats(text, encode, tokenizer_id):
    return {'characters':len(text),'utf8_bytes':len(text.encode('utf-8')),
            'tokens':len(encode(text)),'tokenizer':tokenizer_id}

def serialized_json_stats(obj, encoding='o200k_base'):
    return context_stats(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')),encoding)
