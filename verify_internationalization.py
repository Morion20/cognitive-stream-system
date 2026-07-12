#!/usr/bin/env python3
"""
Verification script for Internationalization System
Checks that all components are properly installed and configured
"""

import sys
import os

def check_prompts():
    """Check that English prompts exist"""
    print("Checking prompts...")
    prompts = [
        "backend/prompts/thinker_system_en.txt",
        "backend/prompts/context_manager_system_en.txt"
    ]
    
    for prompt in prompts:
        if os.path.exists(prompt):
            size = os.path.getsize(prompt)
            print(f"   OK {prompt} ({size} bytes)")
        else:
            print(f"   FAIL {prompt} - NOT FOUND")
            return False
    return True

def check_translator():
    """Check translator module"""
    print("Checking translator module...")
    try:
        from backend.utils.translator import translate_text, translate_thought_block
        print("   OK Translator module imports successfully")
        return True
    except Exception as e:
        print(f"   FAIL Failed to import: {e}")
        return False

def check_translation_library():
    """Check requests library"""
    print("Checking requests library...")
    try:
        import requests
        print("   OK requests library is installed")
        return True
    except ImportError:
        print("   FAIL requests not installed")
        print("   TIP: Run: pip install requests>=2.28.0")
        return False

def check_api_routes():
    """Check API routes are configured"""
    print("Checking API routes...")
    try:
        from backend.api.routes import TranslateRequest
        print("   OK API translation routes configured")
        return True
    except Exception as e:
        print(f"   FAIL Failed to import: {e}")
        return False

def check_frontend():
    """Check frontend has translation integration"""
    print("Checking frontend integration...")
    try:
        with open("frontend/dashboard.js", "r") as f:
            content = f.read()
            checks = [
                ("translateIterationAsync", "Translation function"),
                ("/api/translate/thought", "API endpoint call"),
                ("iteration-translation", "Translation UI element")
            ]
            
            all_ok = True
            for check_str, description in checks:
                if check_str in content:
                    print(f"   OK {description} - found")
                else:
                    print(f"   FAIL {description} - NOT FOUND")
                    all_ok = False
            return all_ok
    except Exception as e:
        print(f"   FAIL Failed to check: {e}")
        return False

def check_requirements():
    """Check requirements.txt"""
    print("Checking requirements.txt...")
    try:
        with open("requirements.txt", "r") as f:
            content = f.read()
            if "requests" in content:
                print("   OK requests in requirements.txt")
                return True
            else:
                print("   FAIL requests not in requirements.txt")
                return False
    except Exception as e:
        print(f"   FAIL Failed to check: {e}")
        return False

def main():
    print("\n" + "="*60)
    print("INTERNATIONALIZATION SYSTEM VERIFICATION")
    print("="*60 + "\n")
    
    checks = [
        ("English Prompts", check_prompts),
        ("Translator Module", check_translator),
        ("Translation Library", check_translation_library),
        ("API Routes", check_api_routes),
        ("Frontend Integration", check_frontend),
        ("Requirements.txt", check_requirements),
    ]
    
    results = []
    for name, check_func in checks:
        try:
            result = check_func()
            results.append((name, result))
        except Exception as e:
            print(f"   FAIL Error: {e}")
            results.append((name, False))
        print()
    
    # Summary
    print("="*60)
    print("SUMMARY")
    print("="*60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "PASS" if result else "FAIL"
        print(f"[{status:4}] {name}")
    
    print(f"\nTotal: {passed}/{total} checks passed")
    
    if passed == total:
        print("\nAll checks passed! System is ready to use.")
        print("\nNext steps:")
        print("1. Start the server: python run.py")
        print("2. Open browser: http://127.0.0.1:8000")
        print("3. Start a task and watch translations appear in Ukrainian!")
        return 0
    else:
        print("\nSome checks failed. Please fix the issues above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
