import { useEffect, useState } from "react";

export type ToastKind = "info" | "warn" | "error";

export interface ToastItem {
  id: string;
  kind: ToastKind;
  title: string;
  message?: string;
  ttlMs?: number;
}

type Listener = (toasts: ToastItem[]) => void;

class ToastStore {
  private items: ToastItem[] = [];
  private listeners = new Set<Listener>();

  subscribe(listener: Listener) {
    this.listeners.add(listener);
    listener(this.items);
    return () => {
      this.listeners.delete(listener);
    };
  }

  push(item: Omit<ToastItem, "id"> & { id?: string }) {
    const id = item.id ?? `toast-${Math.random().toString(36).slice(2, 9)}`;
    const next: ToastItem = { ttlMs: 6000, ...item, id };
    this.items = [...this.items, next];
    this.emit();
    if (next.ttlMs && next.ttlMs > 0) {
      window.setTimeout(() => this.dismiss(id), next.ttlMs);
    }
    return id;
  }

  dismiss(id: string) {
    const before = this.items.length;
    this.items = this.items.filter((t) => t.id !== id);
    if (this.items.length !== before) this.emit();
  }

  private emit() {
    for (const listener of this.listeners) listener(this.items);
  }
}

export const toastStore = new ToastStore();

export function useToast(): ToastItem[] {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  useEffect(() => toastStore.subscribe(setToasts), []);
  return toasts;
}
