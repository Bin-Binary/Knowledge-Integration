import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Cpu, Wrench, CheckCircle2, Loader2, AlertCircle } from 'lucide-react';
import { AgentStep } from '../types/agent';

export const EventBlock: React.FC<{ step: AgentStep }> = ({ step }) => {
  const [expanded, setExpanded] = useState(false);

  const getIcon = () => {
    if (step.status === 'running') return <Loader2 className="w-4 h-4 animate-spin text-blue-500" />;
    if (step.status === 'error') return <AlertCircle className="w-4 h-4 text-red-500" />;
    if (step.type.includes('tool')) return <Wrench className="w-4 h-4 text-amber-600" />;
    if (step.type.includes('intent') || step.type.includes('route')) return <Cpu className="w-4 h-4 text-purple-600" />;
    return <CheckCircle2 className="w-4 h-4 text-emerald-600" />;
  };

  return (
    <div className="my-1.5 border border-slate-200 rounded-lg bg-slate-50/80 text-xs overflow-hidden">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between px-3 py-2 hover:bg-slate-100 transition-colors text-left"
      >
        <div className="flex items-center gap-2 font-medium text-slate-700">
          {getIcon()}
          <span>{step.title}</span>
        </div>
        {expanded ? <ChevronDown className="w-3.5 h-3.5 text-slate-400" /> : <ChevronRight className="w-3.5 h-3.5 text-slate-400" />}
      </button>

      {expanded && (
        <pre className="p-3 bg-slate-900 text-slate-100 overflow-x-auto font-mono text-[11px] leading-relaxed">
          {typeof step.content === 'string' ? step.content : JSON.stringify(step.content, null, 2)}
        </pre>
      )}
    </div>
  );
};
