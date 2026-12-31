export const apiTranslate = {
  /** Translate external text for display; `null` where no service answered. */
  async translate(texts: string[], target: 'ar' | 'en') {
    const { data } = await axios.post<{ translations: (string | null)[] }>(
      'api/v1/translate',
      { texts, target },
      { silent: true }
    );
    return data.translations;
  },
};
