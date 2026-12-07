"""Operator evidence for the single-use AutoCute workflow."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path


SHOT_FIELDS = (
    'clip', 'shot', 'piece_id', 'source_name', 'source_path', 'source_sha256',
    'source_start_s', 'source_end_s', 'output_start_s', 'output_end_s',
    'duration_s', 'frames', 'previous_gap_s', 'overlap_count',
    'ledger_status', 'tmp_deleted', 'segment_sha256', 'output_sha256',
)
SOURCE_FIELDS = (
    'source_name', 'source_path', 'source_sha256', 'source_duration_s',
    'planned_shots', 'planned_s', 'consumed_shots', 'consumed_s',
    'unallocated_s', 'clips_served', 'min_gap_s', 'overlap_pairs', 'guard_misses',
)
CLIP_FIELDS = (
    'clip', 'planned_shots', 'consumed_shots', 'distinct_sources', 'planned_s',
    'frames', 'ledger_status', 'ledger_output_path', 'current_output_path', 'output_sha256', 'cover_sha256',
    'audio_sha256', 'subtitle_ass_sha256',
)
DUP_FIELDS = ('source_name', 'piece_a', 'piece_b', 'clip_a', 'clip_b', 'start_a_s',
              'end_a_s', 'start_b_s', 'end_b_s', 'gap_s', 'overlap_s', 'kind')
VISUAL_FIELDS = ('phase', 'first', 'second', 'max_mean_rgb_error')
EPSILON = 0.000002


def mapping(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return value
    return None


def seconds(value):
    return round(value, 6) if value is not None else ''


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n'


def atomic_write(path, content, encoding='utf-8'):
    fd, temp_path = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding=encoding, newline='') as dest:
            dest.write(content)
        os.replace(temp_path, path)
    finally:
        Path(temp_path).unlink(missing_ok=True)


def csv_text(fields, rows):
    def safe_cell(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    content = io.StringIO(newline='')
    writer = csv.DictWriter(content, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: safe_cell(row.get(key)) for key in fields})
    return content.getvalue()


def read_ledgers(work):
    ledgers = {}
    warnings = []
    directory = work / 'ledger'
    if directory.resolve() != directory:
        return ledgers, ['ไม่อ่าน ledger ที่ชี้ออกจากโฟลเดอร์งาน']
    for path in sorted(directory.glob('clip_*.json')):
        suffix = path.stem.removeprefix('clip_')
        if not (suffix.isascii() and suffix.isdecimal()) or path.resolve() != path:
            continue
        try:
            row = json.loads(path.read_text(encoding='utf-8'))
            clip = int(suffix)
            if not isinstance(row, dict) or row.get('clip') != clip or clip in ledgers:
                raise ValueError('ledger has invalid clip binding')
            ledgers[clip] = row
        except (OSError, ValueError) as exc:
            warnings.append(f'{path.name}: {exc}')
    return ledgers, warnings


def audit_intervals(by_source, guard):
    gaps = {}
    overlap_counts = Counter()
    by_issue_source = defaultdict(list)
    for identity, segments in by_source.items():
        timed = [row for row in segments if number(row.get('start')) is not None
                 and number(row.get('end')) is not None and row['end'] >= row['start']]
        timed.sort(key=lambda row: (row['start'], row['end']))
        previous_end = None
        for index, first in enumerate(timed):
            if previous_end is not None:
                gaps[first['audit_index']] = first['start'] - previous_end
            previous_end = max(previous_end, first['end']) if previous_end is not None else first['end']
            for next_index in range(index + 1, len(timed)):
                second = timed[next_index]
                gap = second['start'] - first['end']
                if gap >= max(guard, 0) - EPSILON:
                    break
                overlap = min(first['end'], second['end']) - second['start']
                kind = 'OVERLAP' if overlap > EPSILON else 'GUARD'
                if kind == 'OVERLAP':
                    overlap_counts[first['audit_index']] += 1
                    overlap_counts[second['audit_index']] += 1
                by_issue_source[identity].append({
                    'source_name': first.get('source', ''), 'piece_a': first.get('id', ''),
                    'piece_b': second.get('id', ''), 'clip_a': first.get('clip', ''),
                    'clip_b': second.get('clip', ''), 'start_a_s': seconds(first['start']),
                    'end_a_s': seconds(first['end']), 'start_b_s': seconds(second['start']),
                    'end_b_s': seconds(second['end']), 'gap_s': seconds(gap),
                    'overlap_s': seconds(max(overlap, 0)), 'kind': kind,
                })
    return gaps, overlap_counts, by_issue_source


def build_tables(work, plan, ledgers):
    source_by_path = {}
    sources = {}
    for source in objects(plan.get('sources')):
        path = str(source.get('path', ''))
        identity = str(source.get('sha256') or path)
        source_by_path[path] = identity
        sources.setdefault(identity, source)

    by_source = defaultdict(list)
    by_clip = defaultdict(list)
    for index, piece in enumerate(objects(plan.get('pieces'))):
        path = str(piece.get('source_path', ''))
        identity = source_by_path.get(path, path)
        clip = piece.get('clip')
        piece = {**piece, 'identity': identity, 'audit_index': index}
        sources.setdefault(identity, {'path': path, 'name': piece.get('source', '')})
        by_source[identity].append(piece)
        if isinstance(clip, int) and not isinstance(clip, bool):
            by_clip[clip].append(piece)

    guard = number(plan.get('guard_seconds')) or 0
    gaps, overlaps, source_issues = audit_intervals(by_source, guard)
    fps = number(plan.get('fps'))
    shot_rows = []
    clip_rows = []
    for clip, pieces in sorted(by_clip.items()):
        ledger = ledgers.get(clip, {})
        current_output = ''
        for folder in ('final', 'staging'):
            candidate = work / folder / f'clip_{clip:03d}.mp4'
            if candidate.resolve() == candidate and candidate.is_file():
                current_output = str(candidate)
                break
        receipts = {row['id']: row for row in objects(ledger.get('pieces'))
                    if isinstance(row.get('id'), str)}
        asset = mapping(mapping(plan.get('asset_hashes')).get(str(clip)))
        offset = 0.0
        frame_total = 0
        consumed = 0
        for piece in sorted(pieces, key=lambda p: number(p.get('shot')) or 0):
            piece_id = str(piece.get('id', ''))
            receipt = receipts.get(piece_id, {})
            frames = number(piece.get('frames')) or 0
            duration = frames / fps if fps and frames else number(piece.get('duration')) or 0
            index = piece['audit_index']
            deleted = receipt.get('deleted') is True
            consumed += int(deleted)
            shot_rows.append({
                'clip': clip, 'shot': piece.get('shot', ''), 'piece_id': piece_id,
                'source_name': piece.get('source', ''), 'source_path': piece.get('source_path', ''),
                'source_sha256': sources[piece['identity']].get('sha256', ''),
                'source_start_s': seconds(number(piece.get('start'))),
                'source_end_s': seconds(number(piece.get('end'))),
                'output_start_s': seconds(offset), 'output_end_s': seconds(offset + duration),
                'duration_s': seconds(duration), 'frames': frames,
                'previous_gap_s': seconds(gaps.get(index)), 'overlap_count': overlaps[index],
                'ledger_status': ledger.get('status', 'UNPROCESSED'), 'tmp_deleted': deleted,
                'segment_sha256': receipt.get('sha256', ''), 'output_sha256': ledger.get('output_sha256', ''),
            })
            offset += duration
            frame_total += frames
        clip_rows.append({
            'clip': clip, 'planned_shots': len(pieces), 'consumed_shots': consumed,
            'distinct_sources': len({p['identity'] for p in pieces}), 'planned_s': seconds(offset),
            'frames': frame_total, 'ledger_status': ledger.get('status', 'UNPROCESSED'),
            'ledger_output_path': ledger.get('output_path', ''), 'current_output_path': current_output,
            'output_sha256': ledger.get('output_sha256', ''),
            'cover_sha256': asset.get('cover', ''), 'audio_sha256': asset.get('audio', ''),
            'subtitle_ass_sha256': asset.get('subtitle_ass', ''),
        })

    rows_by_source = defaultdict(list)
    for row in shot_rows:
        path = str(row['source_path'])
        rows_by_source[source_by_path.get(path, path)].append(row)

    source_rows = []
    for identity, src in sources.items():
        shots = rows_by_source[identity]
        used = [row for row in shots if row['tmp_deleted']]
        source_duration = number(src.get('duration'))
        source_gaps = [row['previous_gap_s'] for row in shots if row['previous_gap_s'] != '']
        kinds = Counter(row['kind'] for row in source_issues[identity])
        # Measure the union of source windows so overlapping plans do not make unused time negative.
        bounds = sorted((row['source_start_s'], row['source_end_s']) for row in shots
                        if row['source_start_s'] != '' and row['source_end_s'] != '')
        union = 0.0
        end_seen = 0.0
        for start, end in bounds:
            if source_duration is not None:
                end = min(end, source_duration)
            union += max(0, end - max(start, end_seen))
            end_seen = max(end_seen, end)
        source_rows.append({
            'source_name': src.get('name', ''), 'source_path': src.get('path', ''),
            'source_sha256': src.get('sha256', ''), 'source_duration_s': seconds(source_duration),
            'planned_shots': len(shots), 'planned_s': seconds(sum(row['duration_s'] for row in shots)),
            'consumed_shots': len(used), 'consumed_s': seconds(sum(row['duration_s'] for row in used)),
            'unallocated_s': seconds(max(0, source_duration - union)) if source_duration is not None else '',
            'clips_served': len({row['clip'] for row in shots}),
            'min_gap_s': min(source_gaps) if source_gaps else '',
            'overlap_pairs': kinds['OVERLAP'], 'guard_misses': kinds['GUARD'],
        })
    duplicate_ids = [piece_id for piece_id, count in Counter(row['piece_id'] for row in shot_rows).items()
                     if count > 1 or not piece_id]
    issues = [issue for rows in source_issues.values() for issue in rows]
    return shot_rows, source_rows, clip_rows, issues, duplicate_ids


def phase_matrix(checks):
    matrix = []
    for name, value in mapping(checks).items():
        detail = mapping(value)
        status = detail.get('status') or detail.get('verdict') or value
        if isinstance(status, bool):
            status = 'PASS' if status else 'FAIL'
        if not isinstance(status, str):
            status = 'NOT_RUN'
        matrix.append({'phase': name, 'status': status.upper(), 'details': detail})
    return matrix


def corrective_action(error):
    if not error:
        return None
    reason = str(error)
    text = reason.lower()
    if 'duplicate shot samples' in text:
        category = 'visual_duplicate'
        action = 'ดูคู่ ID และไฟล์ในตารางช็อต เลือกช่วงหรือฟุตเทจที่มีภาพต่างกัน แล้วสร้างแผนใหม่และตรวจซ้ำ'
    elif any(word in text for word in ('overlap', 'insufficient', 'guard', 'duplicate', 'slot')):
        category = 'allocation'
        action = 'ตรวจคู่ช่วงและไฟล์ที่รายงาน เพิ่มฟุตเทจหรือลดจำนวนช็อต แล้วสร้างแผนใหม่ก่อนเรนเดอร์'
    elif any(word in text for word in ('locked', 'ledger', 'tmp', 'changed', 'hash')):
        category = 'integrity'
        action = 'เก็บแผนและ ledger ตรวจไฟล์และงานที่กำลังรัน ตรวจจุดที่ข้อมูลต่างจากหลักฐานก่อนรันตรวจซ้ำ'
    elif any(word in text for word in ('ffmpeg', 'decode', 'ffprobe', 'frame', 'audio')):
        category = 'media_runtime'
        action = 'ตรวจ log และไฟล์ที่ระบุ แก้การตั้งค่า สตรีมหรือ codec แล้วรันจากแผนและเล่มบันทึกที่ตรวจแล้ว'
    else:
        category = 'undetermined'
        action = 'ตรวจ log และขั้นตอนที่หยุดเพื่อระบุสาเหตุ เก็บหลักฐานรอบนี้ก่อนแก้และตรวจใหม่'
    return {'category': category, 'observed_error': reason, 'next_action_th': action}


def html_table(fields, rows):
    heading = ''.join(f'<th scope="col">{escape(key)}</th>' for key in fields)
    body = ''.join('<tr>' + ''.join(f'<td>{escape(str(row.get(key, "")))}</td>' for key in fields)
                   + '</tr>' for row in rows)
    return f'<div class="scroll"><table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></div>'


def markdown_table(fields, rows):
    def md_cell(value):
        return escape(str(value)).replace('|', '&#124;').replace('\r', ' ').replace('\n', ' ')

    lines = ['| ' + ' | '.join(fields) + ' |', '| ' + ' | '.join(['---'] * len(fields)) + ' |']
    lines.extend('| ' + ' | '.join(md_cell(row.get(key, '')) for key in fields) + ' |' for row in rows)
    return '\n'.join(lines)


def write_report(work, plan, checks, error=None):
    """Keep the latest invocation and a dated snapshot, including partial or failed runs."""
    work = Path(work).resolve()
    target = work / 'report'
    if target.resolve() != target:
        raise ValueError(f'report directory resolves outside its expected path: {target}')
    target.mkdir(parents=True, exist_ok=True)
    history = target / 'history'
    if history.resolve() != history:
        raise ValueError(f'report history directory resolves outside its expected path: {history}')
    history.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    snapshot_path = Path(tempfile.mkdtemp(prefix=now.strftime('%Y%m%dT%H%M%S_%fZ_'), dir=history))

    plan = mapping(plan)
    ledgers, warnings = read_ledgers(work)
    shots, sources, clips, issues, duplicate_ids = build_tables(work, plan, ledgers)
    matrix = phase_matrix(checks)
    status_by_phase = {row['phase']: row['status'] for row in matrix}
    pre_export = status_by_phase.get('pre_export', 'NOT_RUN')
    export_status = status_by_phase.get('export', 'NOT_RUN')
    media_check = mapping(mapping(checks).get('pre_export'))
    visual_issues = [{**pair, 'phase': row['phase']} for row in matrix
                     for pair in objects(row['details'].get('duplicate_pairs'))
                     if row['phase'] != 'export' or not objects(media_check.get('duplicate_pairs'))]
    overlap_count = sum(row['kind'] == 'OVERLAP' for row in issues)
    guard_misses = len(issues) - overlap_count
    source_durations = [row['source_duration_s'] for row in sources if row['source_duration_s'] != '']
    min_gaps = [row['min_gap_s'] for row in sources if row['min_gap_s'] != '']
    rendered = sum(row['ledger_status'] == 'complete' for row in clips)
    consumed = sum(row['tmp_deleted'] for row in shots)
    active_sources = sum(row['planned_shots'] > 0 for row in sources)
    headroom = sum(row['unallocated_s'] for row in sources if row['unallocated_s'] != '')
    planned_seconds = sum(row['duration_s'] for row in shots)
    planned_clip_count = number(plan.get('clips'))
    suspicious = bool(overlap_count or guard_misses or duplicate_ids or warnings)
    if error or suspicious:
        decision = 'FAIL'
    elif pre_export == 'PASS':
        decision = 'PASS'
    elif pre_export == 'FAIL':
        decision = 'FAIL'
    else:
        decision = 'BLOCKED' if pre_export == 'BLOCKED' else 'NOT_RUN'
    analysis = [
        f'แผนใช้ {active_sources}/{len(sources)} ไฟล์ รวม {len(shots)} ช็อต {planned_seconds:.3f} วินาที '
        f'บันทึกลบชิ้นส่วนแล้ว {consumed}/{len(shots)} ช็อต จากคลิปที่เสร็จ {rendered}/{planned_clip_count if planned_clip_count is not None else len(clips)}',
        f'พบช่วงเวลาต้นทางทับกัน {overlap_count} คู่ และระยะเว้นต่ำกว่าเกณฑ์อีก {guard_misses} คู่ '
        f'จากระยะที่บันทึกในแผน (guard {number(plan.get("guard_seconds")) or 0:.3f} วินาที)',
        f'ช่วงต้นทางที่อยู่นอกหน้าต่างในแผนรวม {headroom:.3f} วินาที '
        'ตัวเลขรวมเวลาขอบไฟล์และช่องเว้นระหว่างช็อต ควรดูแถวรายไฟล์ก่อนประเมินว่าตัดช็อตเพิ่มได้เท่าใด',
        'เวลาในคลิปคำนวณจากจำนวนเฟรมในแผน ตารางนี้แสดงการใช้ชิ้นส่วนตาม ledger '
        'ส่วนผลตรวจไฟล์จริงก่อนส่งออกอยู่ในสถานะและรายละเอียดของแต่ละขั้น',
    ]
    if not shots:
        analysis[1] = 'ยังไม่มีข้อมูลช็อตสำหรับประเมินการซ้ำ ตรวจข้อผิดพลาดและสถานะขั้นวางแผน'
    if min_gaps:
        analysis.insert(2, f'ช่องว่างที่สั้นที่สุดระหว่างช่วงจากไฟล์เดียวกัน {min(min_gaps):.6f} วินาที')
    if clips:
        clip_lengths = [row['planned_s'] for row in clips]
        source_counts = [row['distinct_sources'] for row in clips]
        analysis.append(f'คลิปตามแผนยาว {min(clip_lengths):.3f}–{max(clip_lengths):.3f} วินาที '
                        f'และใช้ไฟล์ต้นทางที่ต่างกัน {min(source_counts)}–{max(source_counts)} ไฟล์ต่อคลิป')
    most_used = sorted((row for row in sources if row['planned_shots']),
                       key=lambda row: (-row['planned_shots'], -row['planned_s'], str(row['source_name'])))[:3]
    if most_used:
        prominent = ', '.join(f'{row["source_name"]} {row["planned_shots"]} ช็อต' for row in most_used)
        analysis.append(f'ไฟล์ที่ใช้บ่อยที่สุดในแผน {prominent} ตรวจไฟล์เหล่านี้ก่อนหากต้องการกระจายแหล่งภาพเพิ่มเติม')
    if media_check.get('frames_checked') is not None:
        before_export_issues = len(objects(media_check.get('duplicate_pairs')))
        analysis.append(f'ก่อนส่งออกถอดรหัส {media_check["frames_checked"]} เฟรม '
                        f'จาก {media_check.get("clips_checked", 0)} คลิป ตรวจตัวอย่างภาพ '
                        f'{media_check.get("frame_samples_checked", 0)} เฟรม พบคู่ภาพที่เข้าเกณฑ์ซ้ำ {before_export_issues} คู่')
    if visual_issues:
        analysis.append(f'คู่ภาพที่ระบบแจ้งซ้ำในผลตรวจตามขั้นตอน {len(visual_issues)} รายการ ดู ID ทั้งสองช็อตในตารางคู่ภาพ')
    cause_text = error
    if not cause_text and suspicious:
        cause_text = ', '.join(warnings) if warnings else 'overlap, guard, or duplicate pieces'
    cause = corrective_action(cause_text)
    if cause:
        analysis.append(f'หลักฐานข้อผิดพลาด: {cause["observed_error"]}')
        analysis.append(f'วิธีตรวจแก้: {cause["next_action_th"]}')
    summary = {
        'schema': 'sj88.nonrepeat.report.v1', 'created_utc': now.isoformat(),
        'work': str(work), 'input': plan.get('input'), 'plan_schema': plan.get('schema'),
        'decision': decision, 'pre_export_status': pre_export, 'export_status': export_status,
        'checks': mapping(checks), 'phases': matrix, 'history_snapshot': snapshot_path.name,
        'planned_clips': planned_clip_count, 'complete_clips_from_ledger': rendered,
        'sources': len(sources), 'active_sources': active_sources, 'planned_shots': len(shots),
        'deleted_shots_from_ledger': consumed, 'source_total_seconds': seconds(sum(source_durations)),
        'planned_seconds': seconds(planned_seconds), 'unallocated_seconds': seconds(headroom),
        'minimum_gap_seconds': min(min_gaps) if min_gaps else None,
        'guard_seconds': plan.get('guard_seconds'), 'overlap_pairs': overlap_count,
        'guard_misses': guard_misses, 'duplicate_piece_ids': duplicate_ids, 'interval_issues': issues,
        'visual_duplicate_pairs': visual_issues,
        'warnings': warnings, 'root_cause': cause, 'analysis_th': analysis, 'clips': clips,
        'browser_ui_api_pair': 'BLOCKED_NO_PAIRED_EVIDENCE',
    }
    test_matrix = {
        'schema': 'sj88.nonrepeat.test_matrix.v1', 'overall_media_decision': decision,
        'cases': matrix, 'pair_completeness': 0, 'pair_consistency': 0,
        'paired_ui_api_verdict': 'FAIL', 'paired_evidence': 'BLOCKED_NO_PAIRED_EVIDENCE',
    }

    artifacts = {}
    for name, fields, rows in (
        ('shot_table.csv', SHOT_FIELDS, shots), ('source_usage.csv', SOURCE_FIELDS, sources),
        ('clip_table.csv', CLIP_FIELDS, clips), ('interval_issues.csv', DUP_FIELDS, issues),
    ):
        artifacts[name] = (csv_text(fields, rows), 'utf-8-sig')
    artifacts['summary.json'] = (json_text(summary), 'utf-8')
    artifacts['test_matrix.json'] = (json_text(test_matrix), 'utf-8')

    title = 'AutoCute — รายงานตรวจช็อตและส่งออก'
    tables = [('คลิปผลลัพธ์', CLIP_FIELDS, clips), ('รายการช็อต', SHOT_FIELDS, shots),
              ('การใช้ต้นทาง', SOURCE_FIELDS, sources), ('คู่ช่วงเวลาที่ต้องตรวจ', DUP_FIELDS, issues),
              ('คู่ภาพที่เข้าเกณฑ์ซ้ำ', VISUAL_FIELDS, visual_issues)]
    stage_fields = ('phase', 'status')
    artifact_links = ('summary.json', 'test_matrix.json', 'shot_table.csv', 'source_usage.csv',
                      'clip_table.csv', 'interval_issues.csv')
    md = [f'# {title}', f'**สถานะการตรวจสื่อ** {decision}  ',
          f'**ตรวจรอบสุดท้าย** {pre_export}  ', f'**ขั้นส่งออก** {export_status}',
          '## ขั้นตอนที่รัน', markdown_table(stage_fields, matrix),
          'สถานะ Browser UI + API เป็น BLOCKED เมื่อรันจากสคริปต์และไม่มีหลักฐานจับคู่',
          '## บทวิเคราะห์', '\n'.join(f'- {escape(line)}' for line in analysis),
          ' · '.join(f'[{name}]({name})' for name in artifact_links)]
    for subtitle, fields, rows in tables:
        md.extend((f'## {subtitle}', markdown_table(fields, rows)))
    artifacts['report.md'] = ('\n\n'.join(md) + '\n', 'utf-8')

    html_parts = [f'<h1>{escape(title)}</h1>',
                  f'<p><strong>สถานะการตรวจสื่อ {escape(decision)}</strong> · ตรวจรอบสุดท้าย {escape(pre_export)} '
                  f'· ขั้นส่งออก {escape(export_status)}</p>',
                  '<h2>ขั้นตอนที่รัน</h2>', html_table(stage_fields, matrix)]
    for stage in matrix:
        if stage['details']:
            html_parts.append(f'<details><summary>{escape(stage["phase"])}</summary>'
                             f'<pre>{escape(json_text(stage["details"]))}</pre></details>')
    html_parts.extend(['<p>สถานะ Browser UI + API เป็น BLOCKED เมื่อรันจากสคริปต์และไม่มีหลักฐานจับคู่</p>',
                       '<h2>บทวิเคราะห์</h2><ul>' + ''.join(f'<li>{escape(line)}</li>' for line in analysis) + '</ul>',
                       '<p>' + ' · '.join(f'<a href="{name}">{name}</a>' for name in artifact_links) + '</p>'])
    for subtitle, fields, rows in tables:
        html_parts.extend((f'<h2>{escape(subtitle)}</h2>', html_table(fields, rows)))
    html = ('<!DOCTYPE html><html lang="th"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)}</title>'
            '<style>body{font:16px system-ui,sans-serif;margin:2rem;color:#142235;background:#fcfcfd}'
            'h2{margin-top:2rem}li{margin:.5rem 0}.scroll{overflow:auto}table{border-collapse:collapse;width:100%}'
            'td,th{border:1px solid #cdd6e0;padding:.45rem;text-align:left}th{background:#e9f0f7}'
            'tr:nth-child(even){background:#f3f6f9}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
            '<main>' + '\n'.join(html_parts) + '</main></html>\n')
    artifacts['report.html'] = (html, 'utf-8')
    for directory in (snapshot_path, target):
        for name, (content, encoding) in artifacts.items():
            atomic_write(directory / name, content, encoding)
    return target / 'report.html'
