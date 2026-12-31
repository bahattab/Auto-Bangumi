import type { BangumiAPI, BangumiRule } from '#/bangumi';

type EventSourceStatus = 'OPEN' | 'CONNECTING' | 'CLOSED';

export const apiSearch = {
  get() {
    // shallowRef: ref() would wrap the EventSource in a reactive proxy,
    // which makes the same-stream check `eventSource.value !== es` below always true
    const eventSource = shallowRef<EventSource | null>(null);
    const status = ref<EventSourceStatus>('CLOSED');
    const data = ref<BangumiRule[]>([]);
    const error = ref(false);

    const keyword = ref('');
    const provider = ref('');

    const close = () => {
      if (eventSource.value) {
        eventSource.value.close();
        eventSource.value = null;
        status.value = 'CLOSED';
      }
    };

    const _init = () => {
      status.value = 'CONNECTING';

      const url = `api/v1/search/bangumi?site=${
        provider.value
      }&keywords=${encodeURIComponent(keyword.value)}`;

      const es = new EventSource(url, { withCredentials: true });
      eventSource.value = es;
      es.onopen = () => {
        if (eventSource.value !== es) return;
        status.value = 'OPEN';
      };
      es.onmessage = (e) => {
        // Stale stream replaced by a newer search: close itself and stop appending results
        if (eventSource.value !== es) {
          es.close();
          return;
        }
        const _data = JSON.parse(e.data) as BangumiAPI;
        const { filter, rss_link, ...rest } = _data;
        const newData: BangumiRule = {
          ...rest,
          filter: filter.split(','),
          rss_link: rss_link.split(','),
        };
        // Safety dedup: the server already dedups by subscription link per stream; this guards against abnormal duplicates
        const id = newData.rss_link?.[0] || newData.title_raw;
        if (data.value.some((d) => (d.rss_link?.[0] || d.title_raw) === id)) {
          return;
        }
        data.value = [...data.value, newData];
      };
      es.onerror = (err) => {
        // A stale stream's onerror must never touch shared state (it would close the new stream), but it must close()
        // itself, or the browser keeps auto-reconnecting the finished stream forever (busy loop)
        if (eventSource.value !== es) {
          es.close();
          return;
        }
        // onerror also fires when the server closes the stream after a
        // successful search — only count it as a failure when the connection
        // never opened (auth/server/network problem).
        if (status.value === 'CONNECTING') {
          console.error('EventSource error:', err);
          error.value = true;
        }
        close();
      };
    };

    const open = () => {
      // Close the previous stream before opening a new one, else the old stream leaks: results are appended twice
      // (duplicate entries/tags), and after the server closes it the old stream auto-reconnects forever (busy loop)
      close();
      data.value = [];
      error.value = false;
      _init();
    };

    return {
      keyword,
      provider,
      status,
      data,
      error,
      open,
      close,
    };
  },

  async getProvider() {
    const { data } = await axios.get<string[]>('api/v1/search/provider');
    return data;
  },
};
