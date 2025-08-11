#!/usr/bin/env python3
"""
Optimized Audio to Text Converter
Convert audio files to text using Whisper with enhanced features
"""
import sys
import os
import time
import warnings
import shutil
import argparse
from pathlib import Path
from typing import Optional, Dict, Any

# Suppress FP16 warning
warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")


def check_dependencies() -> bool:
    """
    Check if all required packages and system dependencies are installed

    Returns:
        bool: True if all dependencies are available
    """
    missing_packages = []

    # Check Python packages
    try:
        import whisper
        print("✓ whisper imported successfully")
    except ImportError as e:
        missing_packages.append("openai-whisper")
        print(f"✗ whisper import failed: {e}")

    try:
        import torch
        print(f"✓ torch imported successfully (version: {torch.__version__})")
        # Check if CUDA is available
        if torch.cuda.is_available():
            print(f"✓ CUDA available - GPU acceleration enabled")
        else:
            print("ℹ CPU mode - consider GPU for faster processing")
    except ImportError as e:
        missing_packages.append("torch")
        print(f"✗ torch import failed: {e}")

    try:
        import torchaudio
        print(f"✓ torchaudio imported successfully (version: {torchaudio.__version__})")
    except ImportError as e:
        missing_packages.append("torchaudio")
        print(f"✗ torchaudio import failed: {e}")

    # Check system dependencies
    if not shutil.which("ffmpeg"):
        print("✗ ffmpeg not found in system PATH")
        print("Install: brew install ffmpeg (macOS) or sudo apt install ffmpeg (Ubuntu)")
        return False
    else:
        print("✓ ffmpeg found")

    if missing_packages:
        print(f"\nMissing packages: {', '.join(missing_packages)}")
        print("Install with: pip install " + " ".join(missing_packages))
        return False

    return True


def get_audio_info(audio_file: str) -> Dict[str, Any]:
    """
    Get detailed information about the audio file

    Args:
        audio_file: Path to audio file

    Returns:
        Dictionary with audio file information
    """
    file_size_bytes = os.path.getsize(audio_file)
    file_size_mb = file_size_bytes / (1024 * 1024)

    # Try to get audio duration using ffprobe if available
    duration = "Unknown"
    try:
        import subprocess
        result = subprocess.run([
            'ffprobe', '-v', 'quiet', '-show_entries',
            'format=duration', '-of', 'csv=p=0', audio_file
        ], capture_output=True, text=True, timeout=10)

        if result.returncode == 0:
            duration_seconds = float(result.stdout.strip())
            minutes, seconds = divmod(duration_seconds, 60)
            duration = f"{int(minutes):02d}:{int(seconds):02d}"
    except Exception:
        pass

    return {
        'size_bytes': file_size_bytes,
        'size_mb': file_size_mb,
        'duration': duration,
        'format': Path(audio_file).suffix.lower()
    }


def check_file_constraints(audio_file: str, max_size_mb: float = 100) -> bool:
    """
    Check if audio file meets size and format constraints

    Args:
        audio_file: Path to audio file
        max_size_mb: Maximum file size in MB

    Returns:
        bool: True if file meets constraints
    """
    if not os.path.exists(audio_file):
        print(f"✗ Error: File '{audio_file}' not found")
        return False

    info = get_audio_info(audio_file)

    print(f"📁 File: {Path(audio_file).name}")
    print(f"📏 Size: {info['size_mb']:.1f} MB")
    print(f"⏱️  Duration: {info['duration']}")
    print(f"🎵 Format: {info['format']}")

    if info['size_mb'] > max_size_mb:
        print(f"✗ Error: File size ({info['size_mb']:.1f} MB) exceeds limit of {max_size_mb} MB")
        return False

    # Check supported formats
    supported_formats = {'.mp3', '.wav', '.m4a', '.flac', '.ogg', '.mp4', '.avi', '.mov'}
    if info['format'] not in supported_formats:
        print(f"⚠️  Warning: Format {info['format']} may not be supported")
        print(f"Supported formats: {', '.join(supported_formats)}")

    return True


def load_model_with_fallback(model_size: str = "base") -> Optional[Any]:
    """
    Load Whisper model with SSL fallback and error handling

    Args:
        model_size: Whisper model size

    Returns:
        Loaded whisper model or None if failed
    """
    import whisper

    print(f"🔄 Loading Whisper model: {model_size}")
    start_time = time.time()

    try:
        model = whisper.load_model(model_size)
        load_time = time.time() - start_time
        print(f"✓ Model loaded successfully in {load_time:.1f}s")
        return model

    except Exception as e:
        if "SSL" in str(e) or "certificate" in str(e):
            print("🔧 SSL certificate error detected. Trying workaround...")

            import ssl
            import urllib.request

            # Create unverified SSL context
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE

            # Monkey patch urllib
            original_urlopen = urllib.request.urlopen
            urllib.request.urlopen = lambda url, **kwargs: original_urlopen(url, context=ssl_context, **kwargs)

            try:
                model = whisper.load_model(model_size)
                load_time = time.time() - start_time
                print(f"✓ Model loaded with SSL workaround in {load_time:.1f}s")
                return model
            except Exception as ssl_e:
                print(f"✗ SSL workaround failed: {ssl_e}")
                return None
            finally:
                urllib.request.urlopen = original_urlopen
        else:
            print(f"✗ Model loading failed: {e}")
            return None


def transcribe_audio(model: Any, audio_file: str, **kwargs) -> Optional[str]:
    """
    Transcribe audio file with progress tracking

    Args:
        model: Loaded whisper model
        audio_file: Path to audio file
        **kwargs: Additional transcription options

    Returns:
        Transcribed text or None if failed
    """
    print(f"🎙️  Transcribing: {Path(audio_file).name}")
    start_time = time.time()

    try:
        # Set default transcription options
        options = {
            'language': None,  # Auto-detect
            'task': 'transcribe',
            'fp16': False,  # Use FP32 for CPU
            **kwargs
        }

        result = model.transcribe(audio_file, **options)

        transcribe_time = time.time() - start_time
        text = result["text"].strip()

        # Get additional info if available
        language = result.get("language", "unknown")

        print(f"✓ Transcription completed in {transcribe_time:.1f}s")
        print(f"🌐 Detected language: {language}")
        print(f"📝 Text length: {len(text)} characters")

        return text

    except Exception as e:
        print(f"✗ Transcription failed: {e}")
        return None


def save_transcription(text: str, audio_file: str, output_format: str = "txt") -> str:
    """
    Save transcription to file with metadata

    Args:
        text: Transcribed text
        audio_file: Original audio file path
        output_format: Output format (txt, json, srt)

    Returns:
        Output file path
    """
    import json
    from datetime import datetime

    base_name = Path(audio_file).stem
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if output_format == "json":
        output_file = f"{base_name}_transcription_{timestamp}.json"
        data = {
            "original_file": audio_file,
            "transcription": text,
            "timestamp": datetime.now().isoformat(),
            "model": "whisper",
            "character_count": len(text),
            "word_count": len(text.split())
        }
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    else:
        output_file = f"{base_name}_transcription.txt"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"# Transcription of: {Path(audio_file).name}\n")
            f.write(f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"# Character count: {len(text)}\n")
            f.write(f"# Word count: {len(text.split())}\n\n")
            f.write(text)

    return output_file


def main():
    parser = argparse.ArgumentParser(
        description="Convert audio files to text using OpenAI Whisper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python audio_to_text.py audio.mp3
  python audio_to_text.py audio.wav --model large
  python audio_to_text.py audio.m4a --language en --output json
  python audio_to_text.py audio.mp3 --max-size 200
        """
    )

    parser.add_argument("audio_file", help="Path to audio file")
    parser.add_argument("--model", "-m", default="base",
                        choices=["tiny", "base", "small", "medium", "large"],
                        help="Whisper model size (default: base)")
    parser.add_argument("--language", "-l", default=None,
                        help="Language code (e.g., 'en', 'es', 'fr') or auto-detect if not specified")
    parser.add_argument("--output", "-o", default="txt", choices=["txt", "json"],
                        help="Output format (default: txt)")
    parser.add_argument("--max-size", type=float, default=100,
                        help="Maximum file size in MB (default: 100)")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Enable verbose output")

    args = parser.parse_args()

    print("🎵 Audio to Text Converter")
    print("=" * 40)

    # Check dependencies
    if not check_dependencies():
        sys.exit(1)

    # Import whisper after dependency check
    import whisper

    # Validate input file
    if not check_file_constraints(args.audio_file, args.max_size):
        sys.exit(1)

    # Load model
    model = load_model_with_fallback(args.model)
    if not model:
        print("✗ Failed to load Whisper model")
        sys.exit(1)

    # Transcribe audio
    transcription_options = {}
    if args.language:
        transcription_options['language'] = args.language
    if args.verbose:
        transcription_options['verbose'] = True

    text = transcribe_audio(model, args.audio_file, **transcription_options)

    if not text:
        print("✗ Transcription failed")
        sys.exit(1)

    # Display results
    print("\n" + "=" * 50)
    print("📄 TRANSCRIPTION:")
    print("=" * 50)
    print(text)

    # Save to file
    output_file = save_transcription(text, args.audio_file, args.output)
    print(f"\n💾 Transcription saved to: {output_file}")

    # Summary
    word_count = len(text.split())
    print(f"\n📊 Summary:")
    print(f"   Words: {word_count}")
    print(f"   Characters: {len(text)}")
    print(f"   Output: {output_file}")


if __name__ == "__main__":
    main()