# -*- coding: utf-8 -*-
"""专辑文件夹元数据批量修改工具 —— 图形界面（表格编辑器）

用法:
  1. 选择专辑文件夹 → 扫描，表格列出所有音频及原有元数据
  2. 批量: 选中多行，选字段填值 → 应用到选中 / 清空
  3. 单独: 双击某行 → 编辑该文件全部字段
  4. 封面: 批量嵌入 / 移除
  5. 可撤销: 扫描时自动快照，一键恢复到导入时状态
"""

import os
import queue
import sys
import threading

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, 'lib'))
sys.path.insert(0, BASE_DIR)

import album_tagger_core as core

APP_TITLE = '专辑元数据批量修改工具'

# 表格列
COLUMNS = [
    ('name', '文件名', 200),
    ('title', '标题', 150),
    ('artist', '艺术家', 110),
    ('album', '专辑', 140),
    ('albumartist', '专辑艺术家', 110),
    ('track', '曲目', 50),
    ('disc', '碟号', 45),
    ('year', '年代', 60),
    ('genre', '流派', 70),
    ('composer', '作曲', 90),
    ('cover', '封面', 50),
]


class EditDialog(tk.Toplevel):
    """双击某行 → 单独编辑该文件的所有字段。"""

    def __init__(self, parent, info, on_save):
        super().__init__(parent)
        self.info = info
        self.on_save = on_save
        self.title('编辑 - %s' % info['name'])
        self.geometry('460x520')
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        body = ttk.Frame(self, padding=12)
        body.pack(fill='both', expand=True)

        self.vars = {}
        for i, f in enumerate(core.FIELDS):
            ttk.Label(body, text=core.FIELD_LABELS[f] + ':').grid(
                row=i, column=0, sticky='e', padx=(0, 8), pady=4)
            var = tk.StringVar(value=self.info['tags'].get(f) or '')
            ttk.Entry(body, textvariable=var, width=34).grid(
                row=i, column=1, sticky='we', pady=4)
            self.vars[f] = var

        # 封面
        cov_row = len(core.FIELDS)
        ttk.Label(body, text='封面:').grid(row=cov_row, column=0, sticky='e', padx=(0, 8), pady=4)
        self.cover_var = tk.StringVar()
        self.cover_path = None
        cov_frame = ttk.Frame(body)
        cov_frame.grid(row=cov_row, column=1, sticky='we', pady=4)
        ttk.Label(cov_frame, text='当前: %s' % ('有' if info['has_cover'] else '无'),
                  foreground='#666').pack(side='left')
        ttk.Button(cov_frame, text='选择图片…', command=self._pick_cover).pack(side='left', padx=6)
        ttk.Button(cov_frame, text='移除封面', command=self._clear_cover).pack(side='left')
        ttk.Label(body, textvariable=self.cover_var, foreground='#06c').grid(
            row=cov_row + 1, column=1, sticky='w', padx=(0, 8))

        btns = ttk.Frame(body)
        btns.grid(row=cov_row + 2, column=0, columnspan=2, pady=(14, 0))
        ttk.Button(btns, text='保存', command=self._save).pack(side='left', padx=6)
        ttk.Button(btns, text='取消', command=self.destroy).pack(side='left', padx=6)

        body.columnconfigure(1, weight=1)

    def _pick_cover(self):
        f = filedialog.askopenfilename(
            title='选择封面图片',
            filetypes=[('图片', '*.jpg *.jpeg *.png'), ('所有文件', '*.*')])
        if f:
            self.cover_path = f
            self.cover_var.set('将嵌入: %s' % os.path.basename(f))

    def _clear_cover(self):
        self.cover_path = None
        self.cover_var.set('将移除封面')

    def _save(self):
        fields = {f: var.get().strip() for f, var in self.vars.items()}
        # 单独编辑：对话框显示的就是最终值，空 = 清空
        try:
            core.write_fields(self.info['path'], fields, keep_empty=False)
            if self.cover_path is not None:
                core.embed_cover(self.info['path'], self.cover_path or None)
            self.info['tags'] = core.read_tags(self.info['path'])
            self.info['has_cover'] = core.has_cover(self.info['path'])
            self.on_save(self.info)
            self.destroy()
        except Exception as e:
            messagebox.showerror(APP_TITLE, '保存失败: %s' % e)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry('1180x720')
        self.minsize(1000, 600)

        self.log_queue = queue.Queue()
        self.working = False
        self.infos = []          # 扫描结果 [{path,name,ext,tags,has_cover,error}]
        self.snapshot = None     # 扫描时的快照（用于撤销）

        self._build_ui()
        self.after(120, self._drain_log)

    # ---------------- 界面 ----------------

    def _build_ui(self):
        pad = {'padx': 8, 'pady': 4}

        top = ttk.Frame(self)
        top.pack(fill='x', **pad)
        ttk.Label(top, text='专辑文件夹:').pack(side='left')
        self.folder_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder_var, width=50).pack(
            side='left', fill='x', expand=True, padx=6)
        ttk.Button(top, text='浏览…', command=self._pick_folder).pack(side='left', padx=(0, 4))
        self.btn_scan = ttk.Button(top, text='扫描', command=self._scan)
        self.btn_scan.pack(side='left', padx=(0, 4))
        ttk.Button(top, text='打开文件夹', command=self._open_folder).pack(side='left')

        # 表格
        table_frame = ttk.Frame(self)
        table_frame.pack(fill='both', expand=True, **pad)
        self.tree = ttk.Treeview(table_frame, columns=[c[0] for c in COLUMNS],
                                 show='headings', selectmode='extended')
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor='w', stretch=(key == 'title'))
        vsb = ttk.Scrollbar(table_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')
        self.tree.tag_configure('error', foreground='#b00')
        self.tree.tag_configure('cover', foreground='#060')
        self.tree.bind('<Double-1>', self._on_double_click)
        self.tree.bind('<Delete>', lambda e: self._clear_selected_field())

        # 批量操作栏
        batch = ttk.LabelFrame(self, text=' 批量操作（先选中行，支持 Ctrl/Shift 多选） ')
        batch.pack(fill='x', **pad)
        row1 = ttk.Frame(batch)
        row1.pack(fill='x', padx=8, pady=(6, 2))
        ttk.Label(row1, text='字段:').pack(side='left')
        self.field_combo = ttk.Combobox(
            row1, values=[core.FIELD_LABELS[f] for f in core.FIELDS],
            state='readonly', width=10)
        self.field_combo.current(0)
        self.field_combo.pack(side='left', padx=4)
        ttk.Label(row1, text='值:').pack(side='left')
        self.value_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.value_var, width=34).pack(side='left', padx=4)
        ttk.Button(row1, text='应用到选中', command=self._apply_to_selected).pack(side='left', padx=4)
        ttk.Button(row1, text='清空选中字段', command=self._clear_selected_field).pack(side='left', padx=4)
        ttk.Label(row1, text='(值为空时点“应用到选中”= 清空该字段)', foreground='#888').pack(side='left', padx=8)

        row2 = ttk.Frame(batch)
        row2.pack(fill='x', padx=8, pady=(2, 6))
        ttk.Button(row2, text='嵌入封面到选中…', command=self._embed_cover_selected).pack(side='left', padx=(0, 4))
        ttk.Button(row2, text='移除选中封面', command=self._remove_cover_selected).pack(side='left', padx=4)
        ttk.Label(row2, text='  重命名模板:').pack(side='left', padx=(16, 4))
        self.rename_var = tk.StringVar(value='{track:02d} - {title}')
        ttk.Entry(row2, textvariable=self.rename_var, width=22).pack(side='left', padx=4)
        ttk.Button(row2, text='按标签重命名选中', command=self._rename_selected).pack(side='left', padx=4)
        ttk.Button(row2, text='↩ 撤销（恢复导入时状态）', command=self._undo).pack(side='right', padx=4)

        # 日志
        logf = ttk.LabelFrame(self, text=' 日志 ')
        logf.pack(fill='x', **pad)
        self.log = scrolledtext.ScrolledText(logf, height=8, state='disabled')
        self.log.pack(fill='x', padx=8, pady=6)
        self.log.tag_configure('err', foreground='#b00')
        self.log.tag_configure('ok', foreground='#060')

        self.status = ttk.Label(self, text='就绪', anchor='w', foreground='#555')
        self.status.pack(fill='x', padx=8, pady=(0, 6))

    # ---------------- 工具方法 ----------------

    def _log(self, text, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n', tag or ())
        self.log.see('end')
        self.log.configure(state='disabled')

    def _drain_log(self):
        try:
            while True:
                text, tag = self.log_queue.get_nowait()
                self._log(text, tag)
        except queue.Empty:
            pass
        self.after(120, self._drain_log)

    def _pick_folder(self):
        d = filedialog.askdirectory(title='选择专辑文件夹')
        if d:
            self.folder_var.set(d)

    def _open_folder(self):
        folder = self.folder_var.get().strip()
        if folder and os.path.isdir(folder):
            os.startfile(folder)

    def _set_working(self, on):
        self.working = on
        state = 'disabled' if on else 'normal'
        for b in (self.btn_scan,):
            b.configure(state=state)

    def _selected_infos(self):
        """返回选中行对应的 info 列表。"""
        items = self.tree.selection()
        out = []
        for iid in items:
            idx = int(iid)
            if 0 <= idx < len(self.infos):
                out.append(self.infos[idx])
        return out

    def _refresh_row(self, info):
        """按 info 更新表格行。"""
        iid = str(self.infos.index(info))
        tags = info['tags']
        values = (
            info['name'],
            tags.get('title') or '',
            tags.get('artist') or '',
            tags.get('album') or '',
            tags.get('albumartist') or '',
            tags.get('track') or '',
            tags.get('disc') or '',
            tags.get('year') or '',
            tags.get('genre') or '',
            tags.get('composer') or '',
            '✓' if info['has_cover'] else '',
        )
        tag = 'error' if info.get('error') else ('cover' if info['has_cover'] else '')
        self.tree.item(iid, values=values, tags=(tag,))

    # ---------------- 动作 ----------------

    def _scan(self):
        folder = self.folder_var.get().strip()
        if not folder or not os.path.isdir(folder):
            messagebox.showerror(APP_TITLE, '请先选择有效的专辑文件夹')
            return
        self.tree.delete(*self.tree.get_children())
        self.log_queue.put(('扫描: %s' % folder, None))
        self.infos = core.scan_album(folder)
        for i, info in enumerate(self.infos):
            iid = self.tree.insert('', 'end', iid=str(i))
            self._refresh_row(info)
            if info.get('error'):
                self.log_queue.put(('[无法读取] %s : %s' % (info['name'], info['error']), 'err'))
        # 扫描时建立快照（含文件名），供撤销
        self.snapshot = core.make_snapshot(folder, self.infos)
        n_err = sum(1 for x in self.infos if x.get('error'))
        self.log_queue.put(('共 %d 个音频文件（%d 个读取失败）' % (len(self.infos), n_err), 'ok'))
        self.status.configure(text='已扫描 %d 个文件' % len(self.infos))

    def _on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        info = self.infos[int(iid)]
        if info.get('error'):
            messagebox.showerror(APP_TITLE, '该文件无法读取: %s' % info['error'])
            return
        EditDialog(self, info, on_save=self._refresh_row)

    def _apply_to_selected(self):
        infos = self._selected_infos()
        if not infos:
            messagebox.showinfo(APP_TITLE, '请先选中要修改的行')
            return
        label = self.field_combo.get()
        field = next(f for f in core.FIELDS if core.FIELD_LABELS[f] == label)
        value = self.value_var.get().strip()
        self._batch_write(infos, {field: value})

    def _clear_selected_field(self):
        infos = self._selected_infos()
        if not infos:
            return
        label = self.field_combo.get()
        field = next(f for f in core.FIELDS if core.FIELD_LABELS[f] == label)
        if not messagebox.askyesno(APP_TITLE, '确定清空选中 %d 个文件的「%s」字段？' % (len(infos), label)):
            return
        self._batch_write(infos, {field: ''})

    def _batch_write(self, infos, fields):
        """写字段到多个文件（后台线程），随后刷新行。"""
        if self.working:
            return
        self._set_working(True)
        t = threading.Thread(target=self._batch_worker, args=(infos, fields), daemon=True)
        t.start()

    def _batch_worker(self, infos, fields):
        for info in infos:
            try:
                core.write_fields(info['path'], fields, keep_empty=True)
                info['tags'] = core.read_tags(info['path'])
                self.after(0, self._refresh_row, info)
                self.log_queue.put(('[OK] %s' % info['name'], None))
            except Exception as e:
                self.log_queue.put(('[失败] %s : %s' % (info['name'], e), 'err'))
        self.after(0, self._set_working, False)

    def _embed_cover_selected(self):
        infos = self._selected_infos()
        if not infos:
            messagebox.showinfo(APP_TITLE, '请先选中要修改的行')
            return
        f = filedialog.askopenfilename(
            title='选择封面图片（将嵌入到选中的文件）',
            filetypes=[('图片', '*.jpg *.jpeg *.png'), ('所有文件', '*.*')])
        if not f:
            return
        self._cover_worker(infos, f)

    def _remove_cover_selected(self):
        infos = self._selected_infos()
        if not infos:
            return
        if not messagebox.askyesno(APP_TITLE, '确定移除选中 %d 个文件的封面？' % len(infos)):
            return
        self._cover_worker(infos, None)

    def _cover_worker(self, infos, cover_path):
        if self.working:
            return
        self._set_working(True)

        def worker():
            for info in infos:
                try:
                    core.embed_cover(info['path'], cover_path)
                    info['has_cover'] = core.has_cover(info['path'])
                    self.after(0, self._refresh_row, info)
                    self.log_queue.put(('[OK] 封面 %s → %s' % ('嵌入' if cover_path else '移除', info['name']), None))
                except Exception as e:
                    self.log_queue.put(('[失败] %s : %s' % (info['name'], e), 'err'))
            self.after(0, self._set_working, False)

        threading.Thread(target=worker, daemon=True).start()

    def _rename_selected(self):
        infos = self._selected_infos()
        if not infos:
            messagebox.showinfo(APP_TITLE, '请先选中要重命名的行')
            return
        tpl = self.rename_var.get().strip()
        if not tpl:
            messagebox.showerror(APP_TITLE, '请填写重命名模板')
            return
        if not messagebox.askyesno(APP_TITLE, '确定按模板「%s」重命名选中 %d 个文件？' % (tpl, len(infos))):
            return
        if self.working:
            return
        self._set_working(True)

        def worker():
            for info in infos:
                try:
                    old_path = info['path']
                    new_name = core.rename_file(info, tpl)
                    if new_name != info['name']:
                        new_path = os.path.join(os.path.dirname(old_path), new_name)
                        info['name'] = new_name
                        info['path'] = new_path
                        # 同步快照，保证撤销能找到重命名后的文件
                        if self.snapshot is not None:
                            core.snapshot_update_rename(self.snapshot, old_path, new_path)
                        self.log_queue.put(('[重命名] %s → %s' % (info['name'], new_name), None))
                    self.after(0, self._refresh_row, info)
                except Exception as e:
                    self.log_queue.put(('[失败] %s : %s' % (info['name'], e), 'err'))
            self.after(0, self._set_working, False)

        threading.Thread(target=worker, daemon=True).start()

    def _undo(self):
        if self.working:
            return
        if self.snapshot is None:
            messagebox.showinfo(APP_TITLE, '尚未扫描任何文件夹')
            return
        if not messagebox.askyesno(APP_TITLE, '将把文件夹恢复为本次导入时的状态（标签/封面/文件名）。确定撤销？'):
            return
        self._set_working(True)

        def worker():
            def log(msg, tag=None):
                self.log_queue.put((msg, tag))
            try:
                ok, fail = core.restore_snapshot(self.snapshot, log)
                self.log_queue.put(('===== 撤销完成: 还原 %d, 失败 %d =====' % (ok, fail), 'ok'))
                # 撤销后重新扫描，刷新表格
                folder = self.folder_var.get().strip()
                self.infos = core.scan_album(folder)
                self.after(0, self._rebuild_table)
            except Exception as e:
                self.log_queue.put(('撤销错误: %s' % e, 'err'))
            finally:
                self.after(0, self._set_working, False)

        threading.Thread(target=worker, daemon=True).start()

    def _rebuild_table(self):
        self.tree.delete(*self.tree.get_children())
        for i, info in enumerate(self.infos):
            iid = self.tree.insert('', 'end', iid=str(i))
            self._refresh_row(info)


def main():
    app = App()
    app.mainloop()


if __name__ == '__main__':
    main()
