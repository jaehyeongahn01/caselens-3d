/* 디코딩한 케이스를 최근 사용 순으로 최대 max개만 보관한다. 화면에 보이는 케이스(keep)는 내보내지 않는다. */
(function () {
  function CaseCache(max) {
    const m = new Map();                                  // 삽입 순서 = 오래된 것부터
    return {
      get max() { return max; },
      get size() { return m.size; },
      keys() { return [...m.keys()]; },
      has(k) { return m.has(k); },
      delete(k) { return m.delete(k); },
      get(k) {
        if (!m.has(k)) return undefined;
        const v = m.get(k); m.delete(k); m.set(k, v); return v;     // 최근 사용으로 이동
      },
      put(k, v, keep) {
        const hold = new Set(keep || []); hold.add(k);
        m.delete(k); m.set(k, v);
        for (const old of [...m.keys()]) {
          if (m.size <= max) break;
          if (!hold.has(old)) m.delete(old);
        }
      },
    };
  }
  window.CaseCache = CaseCache;
})();
