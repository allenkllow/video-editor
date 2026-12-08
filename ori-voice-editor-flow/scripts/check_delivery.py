#!/usr/bin/env python3
"""Read-only tutorial delivery checks. Writes only the requested JSON report."""

import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys


def run_probe(path, executable, timeout):
    result = subprocess.run(
        [executable, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
    )
    if result.returncode:
        raise ValueError('ffprobe failed: ' + result.stderr.strip()[:1200])
    return json.loads(result.stdout)


def number(value, fallback=None):
    try:
        result = float(value)
        return result if math.isfinite(result) else fallback
    except (ValueError, TypeError):
        return fallback


def file_record(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return {'path': str(path.resolve()), 'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}


def timestamp(value):
    match = re.fullmatch(r'(\d{2,}):(\d{2}):(\d{2}),(\d{3})', value)
    if not match:
        raise ValueError('invalid SRT timestamp: ' + value)
    hours, minutes, seconds, milliseconds = map(int, match.groups())
    if minutes > 59 or seconds > 59:
        raise ValueError('SRT minutes/seconds out of range: ' + value)
    return 3600 * hours + 60 * minutes + seconds + milliseconds / 1000


def read_srt(path, duration, errors):
    text = path.read_text(encoding='utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').strip()
    blocks = re.split(r'\n\s*\n', text) if text else []
    rows = []
    for index, block in enumerate(blocks, 1):
        lines = block.splitlines()
        try:
            if len(lines) < 3 or lines[0].strip() != str(index):
                raise ValueError('cue IDs must be consecutive from 1 and have nonempty text')
            parts = lines[1].strip().split(' --> ')
            if len(parts) != 2:
                raise ValueError('invalid time range')
            start, end = map(timestamp, parts)
            caption = '\n'.join(lines[2:]).strip()
            if not caption or not 0 <= start < end:
                raise ValueError('empty caption or nonpositive/out-of-range time')
            if rows and start < rows[-1]['end'] - 0.001:
                raise ValueError('overlaps the preceding cue')
            if duration is not None and end > duration + 0.05:
                raise ValueError('ends after the video')
            rows.append({'start': start, 'end': end})
        except ValueError as exc:
            errors.append(f'SRT cue {index}: {exc}')
    if not blocks:
        errors.append('SRT contains no cues')
    return {'cue_count': len(blocks), 'parsed_cues': len(rows),
            'first_start': rows[0]['start'] if rows else None,
            'last_end': rows[-1]['end'] if rows else None}


def units(text):
    # Conservative for UI counters backed by JavaScript strings.
    return len(text.encode('utf-16-le')) // 2


def read_metadata(path, errors):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('metadata must be a JSON object')
    for key, limit in [('title', 100), ('description', 5000)]:
        if not isinstance(data.get(key), str) or not data[key].strip():
            errors.append(f'metadata.{key} must be a nonempty string')
        elif units(data[key]) > limit:
            errors.append(f'metadata.{key} exceeds {limit} characters')
    tags = data.get('tags')
    if not isinstance(tags, list) or any(not isinstance(t, str) or not t.strip() for t in tags):
        errors.append('metadata.tags must be an array of nonempty strings')
        return {'title': data.get('title'), 'tags_count': None}
    if len(set(t.strip().casefold() for t in tags)) != len(tags):
        errors.append('metadata.tags contains case-insensitive duplicates')
    count = sum(units(t) + (2 if any(c.isspace() for c in t) else 0) for t in tags) + max(0, len(tags)-1)
    if count > 500:
        errors.append('metadata.tags exceeds the conservative 500-character estimate')
    return {'title': data.get('title'), 'description_characters': units(data.get('description', '')) if isinstance(data.get('description'), str) else None,
            'tags_count': len(tags), 'tags_characters_estimate': count,
            'note': 'Confirm the actual platform counter when uploading; no approvals or account state are inferred.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', required=True, type=Path)
    parser.add_argument('--srt', required=True, type=Path)
    parser.add_argument('--thumbnail', type=Path)
    parser.add_argument('--metadata', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--expect-size', help='Optional video dimensions, e.g. 1920x1080')
    parser.add_argument('--expect-fps', type=float)
    parser.add_argument('--av-tolerance', type=float, default=0.15)
    parser.add_argument('--thumbnail-max-mib', type=float, default=2.0)
    parser.add_argument('--decode', action='store_true', help='Run one full FFmpeg decode of video and audio')
    parser.add_argument('--ffprobe', default='ffprobe')
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--timeout', type=float, default=300)
    args = parser.parse_args()
    paths = {'video': args.video, 'srt': args.srt, 'thumbnail': args.thumbnail, 'metadata': args.metadata}
    if any(path is not None and args.report.resolve() == path.resolve() for path in paths.values()):
        # Check before dependency/argument validation so even an error cannot replace an input.
        print('Report path must differ from every input file.', file=sys.stderr)
        return 2
    errors = []
    report = {'valid': False, 'scope': 'Mechanical file checks only; no visual review, user approval, or upload confirmation.', 'files': {}, 'errors': errors}
    try:
        if not all(math.isfinite(n) for n in (args.av_tolerance, args.thumbnail_max_mib, args.timeout)):
            raise ValueError('tolerance, thumbnail limit and timeout must be finite')
        if args.av_tolerance < 0 or args.thumbnail_max_mib <= 0 or args.timeout <= 0:
            raise ValueError('tolerance must be nonnegative; thumbnail limit and timeout must be positive')
        if args.expect_fps is not None and (not math.isfinite(args.expect_fps) or args.expect_fps <= 0):
            raise ValueError('--expect-fps must be finite and positive')
        if not shutil.which(args.ffprobe):
            raise ValueError('ffprobe is unavailable; supply --ffprobe or use an existing installation')
        for role, path in paths.items():
            if path is not None:
                if not path.is_file():
                    errors.append(f'{role} file does not exist: {path}')
                else:
                    report['files'][role] = file_record(path)
        duration = None
        if args.video.is_file():
            probe = run_probe(args.video, args.ffprobe, args.timeout)
            videos = [s for s in probe['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')]
            audios = [s for s in probe['streams'] if s['codec_type'] == 'audio']
            if not videos or not audios:
                errors.append('Video must contain both a real video stream and an audio stream')
            else:
                video, audio = videos[0], audios[0]
                fallback = number(probe.get('format', {}).get('duration'))
                duration = number(video.get('duration'), fallback)
                audio_duration = number(audio.get('duration'), fallback)
                fps = float(Fraction(video.get('avg_frame_rate', '0/1')))
                if duration is None or duration <= 0 or audio_duration is None or audio_duration <= 0:
                    errors.append('Cannot establish positive video/audio durations')
                else:
                    delta = abs(number(video.get('start_time'), 0) + duration - number(audio.get('start_time'), 0) - audio_duration)
                    if delta > args.av_tolerance:
                        errors.append(f'Audio/video end times differ by {delta:.4f}s')
                    report['video'] = {'width': video['width'], 'height': video['height'], 'fps': fps, 'duration': duration,
                                       'audio_duration': audio_duration, 'av_end_difference': delta, 'sample_rate': audio.get('sample_rate')}
                if args.expect_size and args.expect_size.lower() != f"{video['width']}x{video['height']}":
                    errors.append('Video dimensions differ from --expect-size')
                if args.expect_fps is not None and abs(fps - args.expect_fps) > 0.02:
                    errors.append('Video frame rate differs from --expect-fps')
        if args.srt.is_file():
            report['subtitles'] = read_srt(args.srt, duration, errors)
        if args.thumbnail and args.thumbnail.is_file():
            thumb = run_probe(args.thumbnail, args.ffprobe, args.timeout)['streams'][0]
            report['thumbnail'] = {'width': thumb.get('width'), 'height': thumb.get('height'), 'codec': thumb.get('codec_name')}
            if thumb.get('codec_name') not in ('mjpeg', 'png'):
                errors.append('Thumbnail must be an actual JPEG or PNG')
            if not thumb.get('height') or abs(thumb.get('width', 0)/thumb['height'] - 16/9) > 0.003:
                errors.append('Thumbnail is not 16:9')
            if thumb.get('width', 0) < 1280 or thumb.get('height', 0) < 720:
                errors.append('Thumbnail is smaller than this workflow\'s 1280x720 target')
            if args.thumbnail.stat().st_size > args.thumbnail_max_mib * 1024**2:
                errors.append('Thumbnail exceeds the configured compatibility size target')
        if args.metadata and args.metadata.is_file():
            report['metadata'] = read_metadata(args.metadata, errors)
        if args.decode and args.video.is_file():
            if not shutil.which(args.ffmpeg):
                raise ValueError('ffmpeg is unavailable for --decode')
            decoded = subprocess.run([args.ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(args.video), '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-'],
                                     capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=args.timeout)
            report['decode'] = {'passed': decoded.returncode == 0, 'errors': decoded.stderr.strip()[:1200]}
            if decoded.returncode or decoded.stderr.strip():
                errors.append('Full decode reported an error')
    except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError, subprocess.TimeoutExpired) as exc:
        errors.append(str(exc))
    report['valid'] = not errors
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['valid'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
