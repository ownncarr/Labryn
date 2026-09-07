'use client';

import React, { useState } from 'react';
import { useLabryn } from '@/lib/store';
import { X, Plus, FolderGit2 } from 'lucide-react';

interface NewProjectModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const NewProjectModal: React.FC<NewProjectModalProps> = ({ isOpen, onClose }) => {
  const { createProject } = useLabryn();
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');

  if (!isOpen) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    createProject(name.trim(), description.trim());
    setName('');
    setDescription('');
    onClose();
  };

  return (
    <div className="fixed inset-0 bg-black/70 backdrop-blur-xs flex items-center justify-center z-50 p-4">
      <div className="w-full max-w-md bg-[#13151b] border border-[#272b3a] rounded-lg shadow-2xl p-5 animate-fade-in text-slate-200">
        <div className="flex items-center justify-between pb-3 border-b border-[#222532]">
          <div className="flex items-center gap-2">
            <FolderGit2 className="w-4 h-4 text-slate-400" />
            <h2 className="text-sm font-semibold tracking-tight">Create New Research Workspace</h2>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-200 p-1 rounded hover:bg-[#1a1d27]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4 text-xs">
          <div>
            <label className="block text-slate-400 font-medium mb-1.5">Project Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Q3 Churn Root Cause or Battery Degradation Study"
              className="w-full bg-[#171922] border border-[#2b3040] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden placeholder:text-slate-600"
              autoFocus
            />
          </div>

          <div>
            <label className="block text-slate-400 font-medium mb-1.5">Description (Optional)</label>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Context about the domain, data source, or key questions to address."
              className="w-full bg-[#171922] border border-[#2b3040] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden placeholder:text-slate-600 resize-none"
            />
          </div>

          <div className="pt-2 flex items-center justify-end gap-2 border-t border-[#222532]">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded hover:bg-[#1b1e28] text-slate-400 hover:text-slate-200 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!name.trim()}
              className="px-4 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium flex items-center gap-1.5 disabled:opacity-50 transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Create Workspace</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
