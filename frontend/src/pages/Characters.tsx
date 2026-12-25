import React, { useState } from 'react';
import { Plus, Trash2, X, ZoomIn } from 'lucide-react';
import type { Character, SwapScope } from '../lib/types';
import { api, mediaUrl } from '../lib/api';
import { SCOPE_LABELS } from '../lib/status';

interface CharactersProps {
  characters: Character[];
  onRefresh: () => Promise<void>;
  onToast: (msg: string) => void;
}

export const Characters: React.FC<CharactersProps> = ({ characters, onRefresh, onToast }) => {
  const [showAdd, setShowAdd] = useState(false);
  const [lightbox, setLightbox] = useState<Character | null>(null);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [tags, setTags] = useState('真人, 五视图');
  const [scope, setScope] = useState<SwapScope>('full');
  const [file, setFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !file) {
      onToast('请填写名称并选择五视图图片');
      return;
    }
    setSaving(true);
    try {
      const fd = new FormData();
      fd.append('name', name.trim());
      fd.append('description', description.trim());
      fd.append('tags', tags);
      fd.append('default_scope', scope);
      fd.append('image', file);
      await api.createCharacter(fd);
      await onRefresh();
      setShowAdd(false);
      setName('');
      setDescription('');
      setFile(null);
      onToast('角色已加入资产库');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '新增失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (c: Character) => {
    if (!confirm(`确认删除角色「${c.name}」？`)) return;
    try {
      await api.deleteCharacter(c.id);
      await onRefresh();
      onToast('已删除角色');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '删除失败');
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="glass-card flex items-center justify-between px-4 py-3">
        <div>
          <h2 className="text-[14px] font-semibold text-white/95">五视图定妆照资产库</h2>
          <p className="text-[11px] text-white/48">所有任务共用，一次入库永久点选复用</p>
        </div>
        <button type="button" onClick={() => setShowAdd(true)} className="glass-btn-primary px-3 py-1.5 text-[12px]">
          <Plus className="h-3.5 w-3.5" />
          <span>新增角色</span>
        </button>
      </div>

      <div className="grid grid-cols-1 gap-[var(--gap-grid)] md:grid-cols-2 xl:grid-cols-3">
        {characters.map((c) => (
          <article key={c.id} className="glass-card glass-card-interactive overflow-hidden">
            <div
              onClick={() => setLightbox(c)}
              className="group relative aspect-[16/9] cursor-pointer overflow-hidden border-b border-white/10 bg-black/40"
            >
              <img
                src={mediaUrl(c.image_path, false, 480)}
                alt={c.name}
                className="h-full w-full object-cover object-top transition-transform duration-300 group-hover:scale-[1.03]"
              />
              <div className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-full border border-white/25 bg-black/45 text-white/85 opacity-0 backdrop-blur-md transition group-hover:opacity-100">
                <ZoomIn className="h-3.5 w-3.5" />
              </div>
            </div>
            <div className="flex flex-col gap-2 p-[var(--pad-card)]">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate text-[14px] font-semibold text-white/95">{c.name}</h3>
                  <div className="mt-0.5 text-[10px] text-white/45">默认范围：{SCOPE_LABELS[c.default_scope] || c.default_scope}</div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(c)}
                  className="glass-btn h-7 w-7 shrink-0 text-white/55 hover:text-white"
                  title="删除"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
              {c.description && (
                <p className="line-clamp-2 text-[11px] leading-relaxed text-white/62">{c.description}</p>
              )}
              {c.tags.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {c.tags.map((t) => (
                    <span key={t} className="glass-pill text-white/70">
                      {t}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </article>
        ))}
      </div>

      {/* Add Modal */}
      {showAdd && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-md"
          onClick={() => setShowAdd(false)}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleCreate}
            className="glass-elevated flex w-full max-w-md flex-col gap-3 p-5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[15px] font-semibold text-white">上传新角色定妆照</h3>
              <button type="button" onClick={() => setShowAdd(false)} className="glass-btn h-7 w-7">
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="角色名称（如：黑卫衣短发男）"
              className="glass-input"
            />
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
              placeholder="外貌、发型、衣着细节（供提示词复用）"
              className="glass-input resize-none"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={tags}
                onChange={(e) => setTags(e.target.value)}
                placeholder="标签，逗号分隔"
                className="glass-input"
              />
              <select
                value={scope}
                onChange={(e) => setScope(e.target.value as SwapScope)}
                className="glass-input cursor-pointer"
              >
                {Object.entries(SCOPE_LABELS).map(([k, v]) => (
                  <option key={k} value={k} className="bg-[#141418]">
                    {v}
                  </option>
                ))}
              </select>
            </div>
            <input
              type="file"
              accept="image/*"
              required
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="glass-input text-[12px]"
            />
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setShowAdd(false)} className="glass-btn px-3 py-1.5 text-[12px]">
                取消
              </button>
              <button type="submit" disabled={saving} className="glass-btn-primary px-4 py-1.5 text-[12px]">
                {saving ? '保存中…' : '入库'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Lightbox */}
      {lightbox && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-lg"
          onClick={() => setLightbox(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="glass-elevated flex max-h-[90vh] w-full max-w-5xl flex-col gap-3 p-4"
          >
            <div className="flex items-center justify-between">
              <div className="text-[14px] font-semibold text-white">{lightbox.name}</div>
              <button type="button" onClick={() => setLightbox(null)} className="glass-btn h-7 w-7">
                <X className="h-4 w-4" />
              </button>
            </div>
            <img
              src={mediaUrl(lightbox.image_path)}
              alt={lightbox.name}
              className="max-h-[75vh] w-full rounded-[var(--r-ctrl)] object-contain bg-black/50"
            />
          </div>
        </div>
      )}
    </div>
  );
};
