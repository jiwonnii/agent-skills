#!/usr/bin/env python3
"""Render a Korean hackathon plan from one validated project/WBS JSON file."""
import argparse
import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, LongTable, PageBreak,
    PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

INK = colors.HexColor('#1C1D1F')
GRAY = colors.HexColor('#6A6D73')
BLUE = colors.HexColor('#0066FF')
PALE = colors.HexColor('#E8F0FF')
LINE = colors.HexColor('#DCE2EB')
STYLES = {}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate(data):
    require(isinstance(data, dict), 'Root must be a JSON object')
    for key in ('title', 'subtitle'):
        require(nonempty(data.get(key)), f'{key}: non-empty text required')
    require(data.get('page_size', 'A4') in ('A4', 'LETTER'), 'page_size: A4 or LETTER')
    for key in ('team', 'version', 'date_label', 'document_label'):
        require(key not in data or nonempty(data[key]), f'{key}: non-empty text required')
    require(isinstance(data.get('assumptions', []), list), 'assumptions must be a list')
    require(all(nonempty(x) for x in data.get('assumptions', [])), 'assumptions: text required')
    overview = data.get('overview', {})
    require(isinstance(overview, dict), 'overview must be an object')
    require(nonempty(overview.get('summary')), 'overview.summary required')
    require(nonempty(overview.get('outcome')), 'overview.outcome required')
    facts = overview.get('facts', [])
    require(isinstance(facts, list) and all(isinstance(r, list) and len(r) == 2 and all(nonempty(v) for v in r) for r in facts), 'overview.facts: two text columns required')
    sections = data.get('sections', [])
    require(isinstance(sections, list), 'sections must be a list')
    for section in sections:
        require(isinstance(section, dict) and nonempty(section.get('title')), 'section.title required')
        require(section.get('placement', 'before_schedule') in ('before_schedule', 'after_schedule'), 'section.placement is invalid')
        require(isinstance(section.get('blocks'), list) and section['blocks'], 'section.blocks required')
        for b in section['blocks']:
            require(isinstance(b, dict), 'block must be an object')
            kind = b.get('type')
            require(kind in ('paragraph', 'heading', 'bullets', 'callout', 'table', 'flow'), f'Unknown block type: {kind}')
            if kind in ('paragraph', 'heading', 'callout'):
                require(nonempty(b.get('text')), f'{kind}.text required')
            if kind == 'callout':
                require(nonempty(b.get('title')), 'callout.title required')
            if kind in ('bullets', 'flow'):
                key = 'items' if kind == 'bullets' else 'steps'
                require(isinstance(b.get(key), list) and b[key] and all(nonempty(x) for x in b[key]), f'{kind}.{key}: text list required')
                if kind == 'flow':
                    require(len(b[key]) <= 5, 'flow: maximum 5 steps')
            if kind == 'table':
                headers, rows = b.get('headers'), b.get('rows')
                require(isinstance(headers, list) and headers and all(nonempty(h) for h in headers), 'table.headers required')
                require(isinstance(rows, list) and rows and all(isinstance(r, list) and len(r) == len(headers) and all(isinstance(v, str) for v in r) for r in rows), 'table.rows: text cells matching headers required')
                ratios = b.get('widths', [1] * len(headers))
                require(isinstance(ratios, list) and len(ratios) == len(headers) and all(numeric(x) and x > 0 for x in ratios), 'table.widths: positive ratios matching headers required')
    sources = data.get('sources', [])
    require(isinstance(sources, list), 'sources must be a list')
    source_ids = set()
    for source in sources:
        require(isinstance(source, dict), 'source must be an object')
        for key in ('id', 'title', 'publisher', 'accessed_at', 'supports'):
            require(nonempty(source.get(key)), f'source.{key} required')
        sid = source['id']
        require(re.fullmatch(r'S[1-9][0-9]*', sid) is not None and sid not in source_ids, f'Invalid or duplicate source ID: {sid}')
        source_ids.add(sid)
        accessed = source['accessed_at']
        require(re.fullmatch(r'\d{4}-\d{2}-\d{2}', accessed) is not None, f'{sid}: accessed_at must be YYYY-MM-DD')
        try:
            date.fromisoformat(accessed)
        except ValueError:
            raise ValueError(f'{sid}: invalid access date')
        has_url, has_location = nonempty(source.get('url')), nonempty(source.get('location'))
        require(has_url != has_location, f'{sid}: provide exactly one url or location')
        if has_url:
            parsed = urlsplit(source['url'])
            require(parsed.scheme in ('http', 'https') and bool(parsed.netloc), f'{sid}: source URL must use http(s)')
    references = set(re.findall(r'\[(S[1-9][0-9]*)\]', json.dumps([overview, sections], ensure_ascii=False)))
    require(references <= source_ids, f'Unknown source references: {sorted(references - source_ids)}')
    schedule = data.get('schedule', {})
    require(isinstance(schedule, dict), 'schedule must be an object')
    total = schedule.get('total_hours')
    require(numeric(total) and total > 0, 'schedule.total_hours must be positive')
    tasks = schedule.get('tasks')
    require(isinstance(tasks, list) and tasks, 'schedule.tasks cannot be empty')
    by_id = {}
    for task in tasks:
        require(isinstance(task, dict), 'task must be an object')
        for key in ('id', 'title', 'deliverable', 'done'):
            require(nonempty(task.get(key)), f'task.{key} required')
        tid = task['id']
        require(len(tid) <= 16 and tid not in by_id, f'Duplicate or overlong task ID: {tid}')
        owners = task.get('owners')
        require(isinstance(owners, list) and owners and all(nonempty(x) for x in owners) and len(set(owners)) == len(owners), f'{tid}: unique owners required')
        start, end = task.get('start'), task.get('end')
        require(numeric(start) and numeric(end) and 0 <= start < end <= total, f'{tid}: require 0 <= start < end <= total_hours')
        deps = task.get('depends_on')
        require(isinstance(deps, list) and all(nonempty(d) for d in deps) and len(set(deps)) == len(deps), f'{tid}: depends_on must be a unique text list')
        by_id[tid] = task
    for task in tasks:
        for dep in task['depends_on']:
            require(dep in by_id, f'{task["id"]}: unknown dependency {dep}')
            require(by_id[dep]['end'] <= task['start'], f'{task["id"]}: starts before dependency {dep} finishes (or dependency cycle)')
    for i, a in enumerate(tasks):
        for b in tasks[i + 1:]:
            shared = set(a['owners']) & set(b['owners'])
            overlap = max(a['start'], b['start']) < min(a['end'], b['end'])
            require(not (shared and overlap), f'Owner overlap: {a["id"]}/{b["id"]}, {sorted(shared)}')
    return sorted(tasks, key=lambda x: (x['start'], x['end'], x['id']))


def h(value):
    return f'{value:g}'


def period(task):
    return f'T+{h(task["start"])} ~ {h(task["end"])}h'


def p(text, style='body'):
    return Paragraph(escape(str(text)).replace('\n', '<br/>'), STYLES[style])


def setup_fonts(regular, bold):
    require(Path(regular).is_file(), f'Korean TTF missing: {regular}; specify --font-regular')
    require(Path(bold).is_file(), f'Korean TTF missing: {bold}; specify --font-bold')
    pdfmetrics.registerFont(TTFont('Hackathon', regular))
    pdfmetrics.registerFont(TTFont('HackathonBold', bold))
    pdfmetrics.registerFontFamily('Hackathon', normal='Hackathon', bold='HackathonBold')
    definitions = {
        'body': dict(fontSize=9.5, leading=16, spaceAfter=12),
        'small': dict(fontSize=8, leading=12, textColor=GRAY, spaceAfter=7),
        'cell': dict(fontSize=8.3, leading=13),
        'cellhead': dict(fontName='HackathonBold', fontSize=8.3, leading=13),
        'heading': dict(fontName='HackathonBold', fontSize=12, leading=19, spaceBefore=12, spaceAfter=8, keepWithNext=True),
        'title': dict(fontName='HackathonBold', fontSize=20, leading=29),
        'cover': dict(fontName='HackathonBold', fontSize=31, leading=44),
        'subtitle': dict(fontSize=14, leading=23, textColor=BLUE),
        'flow': dict(fontName='HackathonBold', fontSize=9, leading=15, alignment=TA_CENTER, textColor=BLUE),
    }
    for name, props in definitions.items():
        options = dict(fontName='Hackathon', textColor=INK, wordWrap='CJK')
        options.update(props)
        STYLES[name] = ParagraphStyle(name, **options)


def fit_text(canvas, text, max_width, font='Hackathon', size=8):
    text = str(text).replace('\n', ' ')
    if pdfmetrics.stringWidth(text, font, size) > max_width:
        while text and pdfmetrics.stringWidth(text + '...', font, size) > max_width:
            text = text[:-1]
        text += '...'
    canvas.drawString(0, 0, text)


def text_at(canvas, x, y, text, width, size=8, color=GRAY, font='Hackathon'):
    canvas.saveState()
    canvas.translate(x, y)
    canvas.setFillColor(color)
    canvas.setFont(font, size)
    fit_text(canvas, text, width, font, size)
    canvas.restoreState()


class Cover(Flowable):
    def __init__(self, data, width, height):
        Flowable.__init__(self)
        self.data, self.width, self.height = data, width, height

    def draw(self):
        c, d = self.canv, self.data
        w, height = self.width, self.height
        # Extend through the margins, with a restrained blue gradient.
        for i in range(130):
            t = i / 129
            c.setFillColor(colors.Color(1 - .12 * (1 - t), 1 - .065 * (1 - t), 1))
            c.rect(-42, -48 + (height + 130) * i / 130, w + 84, (height + 130) / 130 + 1, fill=1, stroke=0)
        c.setStrokeColor(colors.HexColor('#CEE0FF'))
        c.setLineWidth(1.4)
        for rad in (155, 196, 235):
            c.circle(w - 35, 95, rad, stroke=1, fill=0)
        text_at(c, 0, height - 35, 'HACKATHON / PROJECT WHITEPAPER', w, 9, INK, 'HackathonBold')
        text_at(c, 0, height - 112, d.get('document_label', 'HACKATHON PROJECT PLAN'), w, 8.5)
        title = p(d['title'], 'cover')
        _, th = title.wrap(w - 12, 200)
        require(th <= 180, 'Cover title is too long; shorten title')
        top = height - 136
        title.drawOn(c, 0, top - th)
        sub = p(d['subtitle'], 'subtitle')
        _, sh = sub.wrap(w - 8, 140)
        require(sh <= 115, 'Cover subtitle is too long')
        sub.drawOn(c, 0, top - th - sh - 20)
        meta = p('\n'.join([d.get('team', '팀 미정'), d.get('version', '초안'), d.get('date_label', '일정 미정')]), 'body')
        _, mh = meta.wrap(w, 100)
        meta.drawOn(c, 0, max(155, top - th - sh - mh - 55))
        if d.get('assumptions'):
            note = p('작성 가정 / ' + ' · '.join(d['assumptions']), 'small')
            _, nh = note.wrap(w - 12, 120)
            require(nh <= 84, 'Cover assumptions are too long; move detail into overview')
            note.drawOn(c, 0, 26)


class Chapter(Flowable):
    def __init__(self, number, title, width):
        Flowable.__init__(self)
        self.number, self.title, self.width = number, title, width
        self.para = p(title, 'title')
        _, ph = self.para.wrap(width - 67, 130)
        self.height = max(46, ph + 15)

    def draw(self):
        c = self.canv
        text_at(c, 0, self.height - 32, f'{self.number:02d}', 55, 32, colors.HexColor('#A7ACB4'))
        _, ph = self.para.wrap(self.width - 67, self.height)
        self.para.drawOn(c, 67, self.height - ph - 2)
        c.setStrokeColor(LINE)
        c.setLineWidth(.5)
        c.line(67, 2, self.width, 2)


class Timeline(Flowable):
    def __init__(self, tasks, total, width):
        Flowable.__init__(self)
        self.tasks, self.total, self.width = tasks, total, width
        self.height = 58 + 37 * len(tasks)

    def draw(self):
        c, width, height = self.canv, self.width, self.height
        chart_x, chart_w = 206, width - 214
        top, bottom = height - 27, 27
        for i in range(5):
            x = chart_x + chart_w * i / 4
            c.setStrokeColor(LINE)
            c.setLineWidth(.5)
            c.line(x, bottom, x, top)
            text_at(c, x - 4, height - 14, h(self.total * i / 4), 36, 7.5)
        for i, task in enumerate(self.tasks):
            y = top - i * 37 - 23
            text_at(c, 0, y + 6, f'{task["id"]}  {task["title"]}', 196, 8.1, INK)
            text_at(c, 0, y - 7, ' / '.join(task['owners']) + ' · ' + period(task), 196, 7.4)
            x = chart_x + chart_w * task['start'] / self.total
            bar_w = chart_w * (task['end'] - task['start']) / self.total
            c.setFillColor(BLUE)
            c.roundRect(x, y - 2, bar_w, 15, min(3, bar_w / 2), fill=1, stroke=0)
        text_at(c, chart_x, 3, '개발 시작 기준 누적 시간 (h)', chart_w, 8)


class PlanDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Chapter):
            self.chapter = flowable.title
            key = f'chapter-{flowable.number}'
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.title, key, level=0)


def make_table(headers, rows, width, ratios=None):
    ratios = ratios or [1] * len(headers)
    widths = [width * r / sum(ratios) for r in ratios]
    cells = [[p(x, 'cellhead') for x in headers]] + [[p(v, 'cell') for v in row] for row in rows]
    table = LongTable(cells, colWidths=widths, repeatRows=1, hAlign='LEFT')
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), PALE),
        ('LINEBELOW', (0, 0), (-1, 0), .8, BLUE),
        ('LINEBELOW', (0, 1), (-1, -1), .4, LINE),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))
    return table


def blocks_to_story(blocks, width):
    result = []
    for block in blocks:
        kind = block['type']
        if kind in ('paragraph', 'heading'):
            result.append(p(block['text'], 'body' if kind == 'paragraph' else 'heading'))
        elif kind == 'bullets':
            for item in block['items']:
                result.append(p(item))
        elif kind == 'callout':
            inner = [[p(block['title'], 'cellhead')], [p(block['text'], 'body')]]
            table = Table(inner, colWidths=[width])
            table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), PALE), ('BOX', (0, 0), (-1, -1), .5, LINE), ('LEFTPADDING', (0, 0), (-1, -1), 12), ('RIGHTPADDING', (0, 0), (-1, -1), 12), ('TOPPADDING', (0, 0), (-1, 0), 10), ('BOTTOMPADDING', (0, -1), (-1, -1), 10)]))
            result += [table, Spacer(1, 12)]
        elif kind == 'table':
            if block.get('caption'):
                result.append(p(block['caption'], 'small'))
            result += [make_table(block['headers'], block['rows'], width, block.get('widths')), Spacer(1, 14)]
        elif kind == 'flow':
            result.append(p('처리 흐름', 'small'))
            items = [[p(f'{i + 1:02d}\n{step}', 'flow') for i, step in enumerate(block['steps'])]]
            table = Table(items, colWidths=[width / len(items[0])] * len(items[0]))
            table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), PALE), ('INNERGRID', (0, 0), (-1, -1), 2, colors.white), ('TOPPADDING', (0, 0), (-1, -1), 12), ('BOTTOMPADDING', (0, 0), (-1, -1), 12), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
            result += [table, Spacer(1, 15)]
    return result


def compose_sections(data, tasks):
    o = data['overview']
    overview = [{'type': 'paragraph', 'text': o['summary']}]
    if o.get('facts'):
        overview.append({'type': 'table', 'headers': ['항목', '프로젝트 개요'], 'rows': o['facts'], 'widths': [1, 3.8]})
    overview.append({'type': 'callout', 'title': '해커톤 종료 시 보여줄 결과', 'text': o['outcome']})
    before = [s for s in data.get('sections', []) if s.get('placement') != 'after_schedule']
    after = [s for s in data.get('sections', []) if s.get('placement') == 'after_schedule']
    sources = [{'title': '참고자료 · 출처', 'special': 'sources'}] if data.get('sources') else []
    return [{'title': '주제 개요', 'blocks': overview}] + before + [{'title': 'WBS · 작업과 산출물', 'special': 'wbs'}, {'title': '개발 일정 · 타임라인', 'special': 'timeline'}] + after + sources


def render(data, tasks, output):
    size = A4 if data.get('page_size', 'A4') == 'A4' else LETTER
    width, height = size
    doc = PlanDoc(str(output), pagesize=size, leftMargin=42, rightMargin=42, topMargin=74, bottomMargin=48, title=data['title'], author=data.get('team', ''))
    doc.chapter = ''
    frame = Frame(42, 48, width - 84, height - 122, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def header(c, d):
        if d.page == 1:
            return
        text_at(c, 42, height - 34, 'HACKATHON PLAN', 155, 8, INK, 'HackathonBold')
        text_at(c, 215, height - 34, data['title'], width - 257, 7)
        c.setStrokeColor(GRAY)
        c.setLineWidth(.5)
        c.line(42, height - 46, width - 42, height - 46)

    def footer(c, d):
        if d.page == 1:
            return
        c.setStrokeColor(GRAY)
        c.setLineWidth(.5)
        c.line(42, 34, width - 42, 34)
        text_at(c, 42, 20, d.chapter, width - 126, 7)
        c.setFillColor(GRAY)
        c.setFont('Hackathon', 7.5)
        c.drawRightString(width - 42, 20, str(d.page - 1))

    doc.addPageTemplates(PageTemplate(id='plan', frames=[frame], onPage=header, onPageEnd=footer))
    body_w = width - 84
    story = [Cover(data, body_w, height - 123), PageBreak()]
    for num, section in enumerate(compose_sections(data, tasks), 1):
        if num > 1:
            story.append(PageBreak())
        story += [KeepTogether([Chapter(num, section['title'], body_w), Spacer(1, 14)])]
        special = section.get('special')
        if special == 'sources':
            story.append(p('본문의 출처 번호와 아래 자료를 연결해 확인할 수 있습니다. 외부 자료의 사실과 프로젝트의 제안·검증 목표는 구분합니다.'))
            for source in data['sources']:
                entry = [p(f'[{source["id"]}] {source["title"]}', 'heading'),
                         p(f'{source["publisher"]} · 확인일 {source["accessed_at"]}', 'small'),
                         p('사용 근거: ' + source['supports'])]
                if source.get('url'):
                    url = escape(source['url'], {'"': '&quot;'})
                    entry.append(Paragraph(f'<link href="{url}" color="#0066FF">{url}</link>', STYLES['small']))
                else:
                    entry.append(p('확인 위치: ' + source['location'], 'small'))
                story.append(KeepTogether(entry))
        elif special == 'wbs':
            story.append(p('각 작업은 산출물과 완료 조건으로 종료를 판단합니다. 기간은 개발 시작부터의 누적 시간이며 모든 일정은 제안 계획입니다.'))
            rows = []
            for t in tasks:
                detail = f'{t["title"]}\n산출물: {t["deliverable"]}\n완료: {t["done"]}'
                rows.append([t['id'], detail, '\n'.join(t['owners']), period(t), ', '.join(t['depends_on']) or '-'])
            story.append(make_table(['ID', '작업 · 산출물 · 완료 조건', '담당', '시작 ~ 종료', '선행'], rows, body_w, [0.65, 4.4, 1.1, 1.65, 1.0]))
        elif special == 'timeline':
            story.append(p(data['schedule'].get('label', f'총 {h(data["schedule"]["total_hours"])}시간. WBS와 동일한 작업 목록에서 생성한 일정입니다.')))
            chunk_size = math.ceil(len(tasks) / math.ceil(len(tasks) / 14))
            for offset in range(0, len(tasks), chunk_size):
                if offset:
                    story += [PageBreak(), p('개발 일정 · 계속', 'heading')]
                story.append(Timeline(tasks[offset:offset + chunk_size], data['schedule']['total_hours'], body_w))
            story += [Spacer(1, 12), p('막대의 위치는 작업 시간, 각 행의 보조 문구는 담당자와 정확한 기간을 나타냅니다. 빈 시간은 미배정 시간이며 팀의 휴식·버퍼 계획과 함께 확인합니다.', 'small')]
        else:
            story += blocks_to_story(section['blocks'], body_w)
    doc.build(story)


def markdown(data, tasks):
    def cell(s):
        return str(s).replace('|', '\\|').replace('\n', '<br>')

    lines = [f'# {data["title"]}', '', data['subtitle'], '', f'팀: {data.get("team", "미정")} / 버전: {data.get("version", "초안")} / 기준: {data.get("date_label", "미정")}', '', '제작 서체: 한글 TTF 임베딩(기본: 맑은 고딕, 원본 Pretendard의 대체 서체)', '']
    if data.get('assumptions'):
        lines += ['작성 가정: ' + ' / '.join(data['assumptions']), '']
    for section in compose_sections(data, tasks):
        lines += [f'## {section["title"]}', '']
        if section.get('special') == 'sources':
            for source in data['sources']:
                title = source['title'].replace('[', r'\[').replace(']', r'\]')
                label = f'[{title}](<{source["url"]}>)' if source.get('url') else title
                lines += [f'### [{source["id"]}] {label}', '',
                          f'{source["publisher"]} · 확인일 {source["accessed_at"]}', '',
                          '사용 근거: ' + source['supports'], '']
                if source.get('location'):
                    lines += ['확인 위치: ' + source['location'], '']
            continue
        if section.get('special'):
            lines += ['| ID | 작업 | 담당 | 시작 | 종료 | 선행 | 산출물 | 완료 조건 |', '|---|---|---|---|---|---|---|---|']
            for t in tasks:
                vals = [t['id'], t['title'], ', '.join(t['owners']), f'T+{h(t["start"])}h', f'T+{h(t["end"])}h', ', '.join(t['depends_on']) or '-', t['deliverable'], t['done']]
                lines.append('| ' + ' | '.join(cell(v) for v in vals) + ' |')
            lines.append('')
            continue
        for b in section['blocks']:
            kind = b['type']
            if kind == 'heading':
                lines += ['### ' + b['text'], '']
            elif kind == 'paragraph':
                lines += [b['text'], '']
            elif kind == 'callout':
                lines += [f'**{b["title"]}**', '', b['text'], '']
            elif kind == 'bullets':
                for item in b['items']:
                    lines += [item, '']
            elif kind == 'flow':
                lines += [' → '.join(b['steps']), '']
            elif kind == 'table':
                lines += [b.get('caption', ''), '| ' + ' | '.join(cell(v) for v in b['headers']) + ' |', '| ' + ' | '.join(['---'] * len(b['headers'])) + ' |']
                lines += ['| ' + ' | '.join(cell(v) for v in row) + ' |' for row in b['rows']] + ['']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--validate-only', action='store_true')
    parser.add_argument('--font-regular', default='C:/Windows/Fonts/malgun.ttf')
    parser.add_argument('--font-bold', default='C:/Windows/Fonts/malgunbd.ttf')
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
        tasks = validate(data)
        if args.validate_only:
            print(f'Valid: {len(tasks)} tasks, {h(data["schedule"]["total_hours"])} hours, no owner/dependency conflicts')
            return
        require(args.output is not None, '--output required unless --validate-only')
        paths = [args.input.resolve(), args.output.resolve()]
        if args.source:
            paths.append(args.source.resolve())
        require(len(paths) == len(set(paths)), 'Input, output and source paths must differ')
        setup_fonts(args.font_regular, args.font_bold)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        render(data, tasks, args.output)
        if args.source:
            args.source.parent.mkdir(parents=True, exist_ok=True)
            args.source.write_text(markdown(data, tasks), encoding='utf-8')
        print(f'Created: {args.output.resolve()}')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
