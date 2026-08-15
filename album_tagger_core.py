# -*- coding: utf-8 -*-
"""专辑文件夹元数据批量修改工具 —— 核心逻辑（不依赖界面）

支持格式: FLAC (.flac) / M4A (.m4a, .mp4 容器)
功能:
  - 扫描文件夹，读取所有音频文件的元数据
  - 按字段写入 / 清空标签（标题/艺术家/专辑/专辑艺术家/曲目号/碟号/年代/流派/作曲）
  - 嵌入 / 移除专辑封面
  - 按标签可选重命名文件
  - 快照备份，一键恢复到导入时的状态
"""

import os
import time

from mutagen.flac import FLAC, Picture
from mutagen.mp4 import MP4, MP4Cover

SUPPORTED_EXT = {'.flac', '.m4a', '.mp4'}

# 字段顺序与中文名
FIELDS = ('title', 'artist', 'album', 'albumartist', 'track', 'disc',
          'year', 'genre', 'composer')
FIELD_LABELS = {
    'title': '标题', 'artist': '艺术家', 'album': '专辑',
    'albumartist': '专辑艺术家', 'track': '曲目号', 'disc': '碟号',
    'year': '年代', 'genre': '流派', 'composer': '作曲',
}

# FLAC(Vorbis Comment) 字段名
FLAC_MAP = {
    'title': 'TITLE', 'artist': 'ARTIST', 'album': 'ALBUM',
    'albumartist': 'ALBUMARTIST', 'track': 'TRACKNUMBER',
    'disc': 'DISCNUMBER', 'year': 'DATE', 'genre': 'GENRE',
    'composer': 'COMPOSER',
}
# M4A(MP4 atom) 字段名
MP4_MAP = {
    'title': '\xa9nam', 'artist': '\xa9ART', 'album': '\xa9alb',
    'albumartist': 'aART', 'year': '\xa9day', 'genre': '\xa9gen',
    'composer': '\xa9wrt',
}

# ---------------- 读取 ----------------

def _mime_from_path(path):
    return 'image/png' if os.path.splitext(path)[1].lower() == '.png' else 'image/jpeg'


def read_tags(path):
    """读取一个音频文件的全部标签。返回 {字段: 字符串或 None}。
    文件损坏/无法解析时抛出异常，由调用方处理。"""
    tags = {f: None for f in FIELDS}
    ext = os.path.splitext(path)[1].lower()
    if ext == '.flac':
        a = FLAC(path)
        for f, key in FLAC_MAP.items():
            v = a.get(key)
            tags[f] = str(v[0]) if v else None
    else:
        a = MP4(path)
        for f, key in MP4_MAP.items():
            v = a.get(key)
            tags[f] = str(v[0]) if v else None
        trkn = a.get('trkn')
        if trkn:
            tags['track'] = str(trkn[0][0])
        disk = a.get('disk')
        if disk:
            tags['disc'] = str(disk[0][0])
    return tags


def has_cover(path):
    """该文件是否带有封面。无法解析时抛出异常。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.flac':
        return bool(FLAC(path).pictures)
    return bool(MP4(path).get('covr'))


def scan_album(folder):
    """扫描文件夹，返回音频文件信息列表：
    [{path, name, ext, tags: {字段:值}, has_cover: bool}, ...]
    无法解析的文件也会返回，tags 全为 None，error 记录原因。"""
    result = []
    if not os.path.isdir(folder):
        return result
    for name in sorted(os.listdir(folder)):
        if name.startswith('.') or name.startswith('~$'):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext not in SUPPORTED_EXT:
            continue
        path = os.path.join(folder, name)
        info = {'path': path, 'name': name, 'ext': ext, 'tags': {}, 'has_cover': False, 'error': None}
        try:
            info['tags'] = read_tags(path)
            info['has_cover'] = has_cover(path)
        except Exception as e:
            info['error'] = str(e)
        result.append(info)
    return result


# ---------------- 写入 ----------------

def write_fields(path, fields, keep_empty=True):
    """按字段写入标签。fields: {字段: 值或None/''}
    值非空 → 写入；值为空 → keep_empty=True 保留原值，否则清空该字段。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.flac':
        a = FLAC(path)
        for f, val in fields.items():
            key = FLAC_MAP.get(f)
            if key is None:
                continue
            if val is None or val == '':
                if not keep_empty:
                    a.pop(key, None)
            else:
                a[key] = str(val)
        a.save()
    else:
        a = MP4(path)
        for f, val in fields.items():
            key = MP4_MAP.get(f)
            if f == 'track':
                if val is None or val == '':
                    if not keep_empty:
                        a.pop('trkn', None)
                else:
                    a['trkn'] = [(int(val), 0)]
            elif f == 'disc':
                if val is None or val == '':
                    if not keep_empty:
                        a.pop('disk', None)
                else:
                    a['disk'] = [(int(val), 0)]
            elif key is not None:
                if val is None or val == '':
                    if not keep_empty:
                        a.pop(key, None)
                else:
                    a[key] = [str(val)]
        a.save()


def embed_cover(path, cover_path):
    """嵌入封面；cover_path 为 None 表示移除封面。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.flac':
        a = FLAC(path)
        a.clear_pictures()
        if cover_path:
            pic = Picture()
            pic.type = 3
            pic.mime = _mime_from_path(cover_path)
            with open(cover_path, 'rb') as f:
                pic.data = f.read()
            a.add_picture(pic)
        a.save()
    else:
        a = MP4(path)
        a.pop('covr', None)
        if cover_path:
            ext2 = os.path.splitext(cover_path)[1].lower()
            fmt = MP4Cover.FORMAT_PNG if ext2 == '.png' else MP4Cover.FORMAT_JPEG
            with open(cover_path, 'rb') as f:
                data = f.read()
            a['covr'] = [MP4Cover(data, imageformat=fmt)]
        a.save()


# ---------------- 可选重命名 ----------------

TEMPLATE_TOKEN = __import__('re').compile(r'\{(\w+)(?::([^}]*))?\}')


def build_new_name(tags, template, ext):
    """按模板从标签生成新文件名。占位符: {title} {artist} {album}
    {track} {disc}（数字默认补零到 2 位）。"""

    def repl(m):
        name, fmt = m.group(1), m.group(2) or ''
        val = tags.get(name)
        if val is None or val == '':
            raise ValueError('文件缺少字段 {%s}，无法重命名' % name)
        if name in ('track', 'disc'):
            try:
                return format(int(val), fmt) if fmt else '%02d' % int(val)
            except ValueError:
                raise ValueError('字段 {%s} 不是数字: %r' % (name, val))
        return str(val)

    return TEMPLATE_TOKEN.sub(repl, template) + ext


def _unique_path(target):
    if not os.path.exists(target):
        return target
    stem, ext = os.path.splitext(target)
    i = 2
    while os.path.exists('%s (%d)%s' % (stem, i, ext)):
        i += 1
    return '%s (%d)%s' % (stem, i, ext)


def rename_file(info, template):
    """按模板重命名一个文件，返回新文件名（可能和原名相同）。"""
    old = info['path']
    new_name = build_new_name(info['tags'], template, info['ext'])
    if os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(old), new_name))) == \
            os.path.normcase(os.path.abspath(old)):
        return info['name']
    target = _unique_path(os.path.join(os.path.dirname(old), new_name))
    os.rename(old, target)
    return os.path.basename(target)


# ---------------- 快照 / 撤销 ----------------

def _read_state(path):
    """读取文件当前状态（标签+封面），用于快照。
    orig_path 是快照建立时的原始路径（撤销时还原文件名用），
    path/name 为文件当前位置（重命名后会被更新）。"""
    tags = read_tags(path)
    state = {'orig_path': path, 'path': path, 'name': os.path.basename(path),
             'tags': tags}
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == '.flac':
            a = FLAC(path)
            if a.pictures:
                pic = a.pictures[0]
                state['cover'] = {'data': pic.data, 'mime': pic.mime, 'type': pic.type}
        else:
            a = MP4(path)
            covr = a.get('covr')
            if covr:
                state['cover'] = {'data': bytes(covr[0]),
                                  'imageformat': int(covr[0].imageformat)}
    except Exception:
        pass
    return state


def restore_state(state):
    """把文件恢复为快照时的状态（标签+封面）。"""
    path = state['path']
    tags = state.get('tags') or {}
    cover = state.get('cover')
    write_fields(path, tags, keep_empty=False)
    ext = os.path.splitext(path)[1].lower()
    if ext == '.flac':
        a = FLAC(path)
        a.clear_pictures()
        if cover:
            pic = Picture()
            pic.type = cover.get('type', 3)
            pic.mime = cover.get('mime', 'image/jpeg')
            pic.data = cover['data']
            a.add_picture(pic)
        a.save()
    else:
        a = MP4(path)
        a.pop('covr', None)
        if cover:
            a['covr'] = [MP4Cover(cover['data'],
                                  imageformat=cover.get('imageformat', MP4Cover.FORMAT_JPEG))]
        a.save()


def make_snapshot(folder, infos=None):
    """为文件夹内（或指定 infos）的所有文件建立快照。"""
    if infos is None:
        infos = scan_album(folder)
    return {
        'folder': folder,
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'files': [_read_state(info['path']) for info in infos],
    }


def snapshot_update_rename(snapshot, old_path, new_path):
    """重命名文件后调用：让快照里的条目指向新位置（撤销时才能找到文件）。"""
    old_norm = os.path.normcase(os.path.abspath(old_path))
    for st in snapshot.get('files', []):
        if os.path.normcase(os.path.abspath(st['path'])) == old_norm:
            st['path'] = new_path
            st['name'] = os.path.basename(new_path)
            return True
    return False


def restore_snapshot(snapshot, log):
    """恢复快照：还原所有文件标签+封面，并把重命名过的文件还原为原始名。"""
    folder = snapshot.get('folder')
    ok = fail = 0
    for state in snapshot['files']:
        try:
            orig = state['orig_path']
            cur = state['path']
            # 兜底：若记录的当前位置不存在，按文件名在文件夹里找
            if not os.path.exists(cur) and folder:
                cand = os.path.join(folder, state['name'])
                if os.path.exists(cand):
                    cur = cand
            if not os.path.exists(cur):
                raise FileNotFoundError('找不到文件: %s' % os.path.basename(cur))
            restore_state({**state, 'path': cur})
            # 还原原始文件名
            if os.path.normcase(os.path.abspath(cur)) != os.path.normcase(os.path.abspath(orig)):
                if os.path.exists(orig):
                    os.remove(orig)  # 原始名已被占用（罕见），让位给还原
                os.rename(cur, orig)
                log('[已还原] %s ← %s' % (os.path.basename(orig), os.path.basename(cur)))
            else:
                log('[已还原] %s' % state['name'])
            ok += 1
        except Exception as e:
            log('[还原失败] %s : %s' % (state['name'], e))
            fail += 1
    return (ok, fail)
