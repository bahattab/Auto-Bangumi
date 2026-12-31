/**
 * Building search source URL templates for NexusPHP PT sites (e.g. Audiences.me).
 * The template goes to the backend search_provider, which uses str.replace to swap
 * the literal "%s" for the search term, so %s must be kept as is and not encoded.
 */
import { describe, expect, it } from 'vitest';
import {
  buildNexusPhpSearchUrl,
  isValidNexusPhpCategoryIds,
} from '../nexusphp';

describe('buildNexusPhpSearchUrl', () => {
  it('should build a torrentrss URL template when given base URL and passkey', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'abc123',
    });
    expect(url).toBe(
      'https://audiences.me/torrentrss.php?rows=50&linktype=dl&passkey=abc123&search=%s'
    );
  });

  it('should keep the literal %s placeholder unencoded', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'abc123',
    });
    expect(url.endsWith('search=%s')).toBe(true);
  });

  it('should emit a per-category flag when a category ID is provided', () => {
    // Stock NexusPHP torrentrss.php only recognizes category params of the form cat<ID>=1;
    // a bare cat=<ID> is silently ignored
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'abc123',
      categoryId: '402',
    });
    expect(url).toContain('&cat402=1&search=%s');
    expect(url).not.toContain('cat=402');
  });

  it('should emit one flag per comma-separated category ID', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'abc123',
      categoryId: '402, 403',
    });
    expect(url).toContain('&cat402=1&cat403=1&search=%s');
  });

  it('should omit the cat parameter when the category ID is blank', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'abc123',
      categoryId: '  ',
    });
    expect(url).not.toContain('cat');
  });

  it('should strip trailing slashes from the base URL', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me/',
      passkey: 'abc123',
    });
    expect(url).toContain('audiences.me/torrentrss.php');
  });

  it('should prepend https scheme when the base URL has none', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'audiences.me',
      passkey: 'abc123',
    });
    expect(url.startsWith('https://audiences.me/')).toBe(true);
  });

  it('should URL-encode reserved characters in the passkey', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: 'https://audiences.me',
      passkey: 'a&b=c',
    });
    expect(url).toContain('passkey=a%26b%3Dc');
  });

  it('should trim surrounding whitespace from inputs', () => {
    const url = buildNexusPhpSearchUrl({
      baseUrl: ' https://audiences.me ',
      passkey: ' abc123 ',
    });
    expect(url).toBe(
      'https://audiences.me/torrentrss.php?rows=50&linktype=dl&passkey=abc123&search=%s'
    );
  });
});

describe('isValidNexusPhpCategoryIds', () => {
  it('should accept an empty input as no filter', () => {
    expect(isValidNexusPhpCategoryIds('')).toBe(true);
    expect(isValidNexusPhpCategoryIds('  ')).toBe(true);
  });

  it('should accept a single numeric ID', () => {
    expect(isValidNexusPhpCategoryIds('402')).toBe(true);
  });

  it('should accept comma-separated numeric IDs with spaces and a trailing comma', () => {
    expect(isValidNexusPhpCategoryIds('402, 403,')).toBe(true);
  });

  it('should reject non-numeric IDs', () => {
    expect(isValidNexusPhpCategoryIds('abc')).toBe(false);
    expect(isValidNexusPhpCategoryIds('402,abc')).toBe(false);
    expect(isValidNexusPhpCategoryIds('4 02')).toBe(false);
  });
});
