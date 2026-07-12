"""
Translation service for auto-translating agent responses
Using MyMemory API (free, no API key needed)
"""
import requests
import logging
import re
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Cache for translations to avoid redundant API calls
translation_cache: Dict[str, str] = {}

# MyMemory API endpoint
MYMEMORY_API = "https://api.mymemory.translated.net/get"

def translate_text(text: str, source_lang: str = "en", target_lang: str = "uk") -> str:
    """
    Translate text using MyMemory API (free, no API key needed)
    Handles text longer than 500 chars by splitting into sentences
    
    Args:
        text: Text to translate
        source_lang: Source language code (default: "en")
        target_lang: Target language code (default: "uk" for Ukrainian)
    
    Returns:
        Translated text or original if translation fails
    """
    if not text or len(text.strip()) < 2:
        return text
    
    # Check cache
    cache_key = f"{text[:50]}_{source_lang}_{target_lang}"
    if cache_key in translation_cache:
        return translation_cache[cache_key]
    
    # MyMemory API has 500 char limit, so split long text
    if len(text) > 450:  # Leave buffer
        return _translate_long_text(text, source_lang, target_lang)
    
    try:
        # Use MyMemory API
        params = {
            "q": text,
            "langpair": f"{source_lang}|{target_lang}"
        }
        
        response = requests.get(MYMEMORY_API, params=params, timeout=5)
        response.raise_for_status()
        
        data = response.json()
        if data.get("responseStatus") == 200:
            translated = data.get("responseData", {}).get("translatedText", text)
            
            # Cache result
            translation_cache[cache_key] = translated
            
            logger.debug(f"OK Translated: {text[:30]}... -> {translated[:30]}...")
            return translated
        else:
            logger.warning(f"Translation API error: {data.get('responseDetails', 'Unknown error')}")
            return text
        
    except Exception as e:
        logger.warning(f"Translation error: {e}. Returning original text.")
        return text

def _translate_long_text(text: str, source_lang: str, target_lang: str) -> str:
    """
    Translate long text by splitting into sentences
    """
    # Split by sentences (. ! ? \n)
    # Split but keep delimiters
    sentences = re.split(r'(?<=[.!?\n])\s+', text)
    
    translated_sentences = []
    current_chunk = ""
    
    for sentence in sentences:
        if not sentence.strip():
            continue
            
        # If adding this sentence would exceed limit, translate current chunk
        if len(current_chunk) + len(sentence) > 450 and current_chunk:
            translated_chunk = translate_text(current_chunk, source_lang, target_lang)
            translated_sentences.append(translated_chunk)
            current_chunk = sentence
        else:
            current_chunk = (current_chunk + " " + sentence).strip()
    
    # Translate remaining chunk
    if current_chunk:
        translated_chunk = translate_text(current_chunk, source_lang, target_lang)
        translated_sentences.append(translated_chunk)
    
    return " ".join(translated_sentences)

def translate_thought_block(thought_text: str, target_lang: str = "uk") -> dict:
    """
    Translate a thought block keeping structure intact
    
    Example input:
    [THOUGHT_3] Found bottleneck: DB queries without indexes slow system 80%. [/THOUGHT]
    [QUESTION] Which tables are most frequently used? [/QUESTION]
    
    Returns:
    {
        "original_uk": "[ДУМКА_3] Виявив вузьке місце: запити до БД... [/ДУМКА]...",
        "original_en": "[THOUGHT_3]...",
        "translated_uk": "[ДУМКА_3] Виявив вузьке місце... [/ДУМКА]..."
    }
    """
    try:
        # Translate the text
        translated = translate_text(thought_text, source_lang="en", target_lang=target_lang)
        
        # Replace English tags with target language tags
        if target_lang == "uk":
            translated = translated.replace("[THOUGHT_", "[ДУМКА_")
            translated = translated.replace("[/THOUGHT]", "[/ДУМКА]")
            translated = translated.replace("[QUESTION]", "[ПИТАННЯ]")
            translated = translated.replace("[/QUESTION]", "[/ПИТАННЯ]")
            translated = translated.replace("[DATA_FOR_THINKER]", "[ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]")
            translated = translated.replace("[/DATA_FOR_THINKER]", "[/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]")
            translated = translated.replace("[COMMAND_FOR_SYSTEM]", "[КОМАНДА_ДЛЯ_СИСТЕМИ]")
            translated = translated.replace("[/COMMAND_FOR_SYSTEM]", "[/КОМАНДА_ДЛЯ_СИСТЕМИ]")
            translated = translated.replace("FOCUS:", "ФОКУС:")
            translated = translated.replace("FACTS:", "ФАКТИ:")
            translated = translated.replace("PROGRESS:", "ПРОГРЕС:")
            translated = translated.replace("NEXT:", "НАСТУПНЕ:")
            translated = translated.replace("MODE:", "РЕЖИМ:")
            translated = translated.replace("PRIORITY:", "ПРИОРИТЕТ:")
        
        return {
            "original_en": thought_text,
            "original_uk": thought_text,  # Will be filled if user provides Ukrainian input
            "translated": translated,
            "target_lang": target_lang
        }
    except Exception as e:
        logger.error(f"Error translating thought block: {e}")
        return {
            "original_en": thought_text,
            "original_uk": thought_text,
            "translated": thought_text,
            "target_lang": target_lang
        }

# Test function
if __name__ == "__main__":
    test_text = "Found bottleneck: DB queries without indexes slow system 80%."
    print(f"Original: {test_text}")
    print(f"Translated: {translate_text(test_text)}")
    
    test_thought = "[THOUGHT_3] Found bottleneck: DB queries without indexes slow system 80%. [/THOUGHT]\n[QUESTION] Which tables are most frequently used? [/QUESTION]"
    result = translate_thought_block(test_thought)
    print(f"\nThought translation:\n{result['translated']}")
