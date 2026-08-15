# -*- coding: utf-8 -*-
"""自测脚本：用 ffmpeg 生成测试音频 → 测试扫描/批量写入/单独修改/封面/撤销。
用法: python selftest.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, 'lib'))
sys.path.insert(0, BASE_DIR)

import album_tagger_core as core

FFMPEG = r'D:\ffmpeg\bin\ffmpeg.exe'
PASS = 0
FAIL = 0

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        print('  [FAIL] %s %s' % (name, detail))


def make_audio(folder, fname, codec):
    src = os.path.join(folder, fname)
    subprocess.run(
        [FFMPEG, '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.3',
         '-c:a', codec, src],
        capture_output=True, check=True)
    return src


def make_cover(folder):
    src = os.path.join(folder, 'cover.jpg')
    subprocess.run(
        [FFMPEG, '-y', '-f', 'lavfi', '-i', 'color=c=blue:size=64x64',
         '-frames:v', '1', src],
        capture_output=True, check=True)
    return src


def main():
    print('== 生成测试专辑 ==')
    tmp = tempfile.mkdtemp(prefix='album_tagger_test_')
    try:
        names = [
            ('夜的第七章.flac', 'flac'),
            ('以父之名.flac', 'flac'),
            ('七里香.flac', 'flac'),
            ('青花瓷.m4a', 'aac'),
            ('东风破.m4a', 'aac'),
        ]
        for fname, codec in names:
            make_audio(tmp, fname, codec)
        cover = make_cover(tmp)
        print('  测试目录: %s' % tmp)

        print('== 扫描读取 ==')
        infos = core.scan_album(tmp)
        check('扫描到 5 个文件', len(infos) == 5, 'n=%d' % len(infos))
        check('初始无标题', all((i['tags'].get('title') is None) for i in infos))
        check('初始无封面', all(not i['has_cover'] for i in infos))

        print('== 批量写入字段 ==')
        fields = {'artist': '周杰伦', 'album': '依然范特西', 'albumartist': '杰威尔音乐',
                  'year': '2006', 'genre': 'Pop', 'composer': '周杰伦'}
        for info in infos:
            core.write_fields(info['path'], fields, keep_empty=True)
        tags0 = core.read_tags(os.path.join(tmp, '夜的第七章.flac'))
        check('FLAC 艺术家', tags0['artist'] == '周杰伦', repr(tags0['artist']))
        check('FLAC 专辑', tags0['album'] == '依然范特西')
        check('FLAC 年代', tags0['year'] == '2006')
        check('FLAC 流派', tags0['genre'] == 'Pop')
        tags_m4a = core.read_tags(os.path.join(tmp, '青花瓷.m4a'))
        check('M4A 艺术家', tags_m4a['artist'] == '周杰伦')
        check('M4A 专辑', tags_m4a['album'] == '依然范特西')
        check('M4A 作曲', tags_m4a['composer'] == '周杰伦')

        print('== 单独修改标题/曲目号 ==')
        core.write_fields(os.path.join(tmp, '夜的第七章.flac'),
                          {'title': '夜的第七章', 'track': '1'}, keep_empty=True)
        tags0 = core.read_tags(os.path.join(tmp, '夜的第七章.flac'))
        check('单独标题', tags0['title'] == '夜的第七章')
        check('FLAC 曲目号', tags0['track'] == '1')
        core.write_fields(os.path.join(tmp, '青花瓷.m4a'),
                          {'title': '青花瓷', 'track': '5'}, keep_empty=True)
        tags_m4a = core.read_tags(os.path.join(tmp, '青花瓷.m4a'))
        check('M4A 曲目号', tags_m4a['track'] == '5')

        print('== 封面嵌入/移除 ==')
        core.embed_cover(os.path.join(tmp, '夜的第七章.flac'), cover)
        check('FLAC 有封面', core.has_cover(os.path.join(tmp, '夜的第七章.flac')))
        core.embed_cover(os.path.join(tmp, '青花瓷.m4a'), cover)
        check('M4A 有封面', core.has_cover(os.path.join(tmp, '青花瓷.m4a')))
        core.embed_cover(os.path.join(tmp, '青花瓷.m4a'), None)
        check('M4A 移除封面', not core.has_cover(os.path.join(tmp, '青花瓷.m4a')))

        print('== 快照撤销 ==')
        # 快照在重命名之前建立（与 GUI 扫描时建快照的行为一致）
        snapshot = core.make_snapshot(tmp)
        # 重命名一个文件（并同步快照，模拟 GUI 行为）
        info_rn = next(i for i in core.scan_album(tmp) if i['name'] == '夜的第七章.flac')
        old_path = info_rn['path']
        new = core.rename_file(info_rn, '{track:02d} - {title}')
        core.snapshot_update_rename(snapshot, old_path, os.path.join(tmp, new))
        check('重命名成功', new == '01 - 夜的第七章.flac', new)
        check('重命名后文件存在', os.path.exists(os.path.join(tmp, new)))
        # 再把一个文件改乱
        core.write_fields(os.path.join(tmp, new),
                          {'title': '乱改', 'artist': '某人'}, keep_empty=False)
        logs = []
        ok, fail = core.restore_snapshot(snapshot, logs.append)
        check('撤销还原 5 个', ok == 5, 'ok=%d' % ok)
        restored = core.read_tags(os.path.join(tmp, '夜的第七章.flac'))
        # 快照在“批量写入+单独修改”之后建立，所以还原后应回到那时的值
        check('撤销后标题还原为快照值', restored['title'] == '夜的第七章', repr(restored['title']))
        check('撤销后艺术家还原为快照值', restored['artist'] == '周杰伦', repr(restored['artist']))
        check('撤销后文件名还原', os.path.exists(os.path.join(tmp, '夜的第七章.flac')))

        print('== 清空字段(keep_empty=False) ==')
        core.write_fields(os.path.join(tmp, '七里香.flac'),
                          {'artist': ''}, keep_empty=False)
        tags = core.read_tags(os.path.join(tmp, '七里香.flac'))
        check('清空后艺术家为空', tags['artist'] is None)
        core.write_fields(os.path.join(tmp, '七里香.flac'),
                          {'artist': ''}, keep_empty=True)
        tags = core.read_tags(os.path.join(tmp, '七里香.flac'))
        check('keep_empty=True 时空值不覆盖', tags['artist'] is None)

        print('== 读取无法解析的文件 ==')
        bad = os.path.join(tmp, '损坏测试.m4a')
        with open(bad, 'wb') as f:
            f.write(b'not a real audio file')
        infos2 = core.scan_album(tmp)
        bad_info = next((i for i in infos2 if i['name'] == '损坏测试.m4a'), None)
        check('损坏文件标记 error', bad_info is not None and bad_info.get('error'))

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 结果: %d PASS, %d FAIL ==' % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
