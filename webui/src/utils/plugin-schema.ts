import type { JsonSchema, JsonSchemaProperty } from '#/plugins';

export type SchemaFieldKind =
  | 'text'
  | 'password'
  | 'number'
  | 'switch'
  | 'select'
  | 'tags'
  | 'objects'
  | 'unsupported';

export interface SchemaField {
  key: string;
  label: string;
  description: string;
  kind: SchemaFieldKind;
  /** Candidate values for select */
  options: (string | number)[];
  /** integer fields are rounded after input */
  integer: boolean;
  /** Fields of each row of objects (array of objects) */
  itemFields: SchemaField[];
  default: unknown;
  /** Listed in the schema's required list (fields without a default in pydantic) */
  required: boolean;
  /** Optional field (anyOf includes null); saved as null when cleared */
  nullable: boolean;
  /** Value range of number fields */
  minimum?: number;
  maximum?: number;
}

/** Resolve pydantic's $ref and Optional (anyOf: [T, null]) */
function resolve(
  prop: JsonSchemaProperty,
  defs: Record<string, JsonSchemaProperty>
): JsonSchemaProperty {
  if (prop.$ref) {
    const name = prop.$ref.split('/').pop() ?? '';
    return { ...defs[name], ...prop, $ref: undefined };
  }
  if (prop.anyOf) {
    const inner = prop.anyOf.find((p) => p.type !== 'null');
    if (inner) return { ...resolve(inner, defs), ...prop, anyOf: undefined };
  }
  return prop;
}

function kindOf(
  prop: JsonSchemaProperty,
  items: JsonSchemaProperty | undefined
): SchemaFieldKind {
  if (prop.enum) return 'select';
  switch (prop.type) {
    case 'string':
      return prop.secret || prop.writeOnly || prop.format === 'password'
        ? 'password'
        : 'text';
    case 'integer':
    case 'number':
      return 'number';
    case 'boolean':
      return 'switch';
    case 'array':
      if (items?.type === 'string') return 'tags';
      return items?.properties ? 'objects' : 'unsupported';
    default:
      return 'unsupported';
  }
}

function buildFields(
  properties: Record<string, JsonSchemaProperty>,
  defs: Record<string, JsonSchemaProperty>,
  required: string[] = []
): SchemaField[] {
  return Object.entries(properties).map(([key, raw]) => {
    const prop = resolve(raw, defs);
    const items = prop.items && resolve(prop.items, defs);
    return {
      key,
      label: prop.title ?? key,
      description: prop.description ?? '',
      kind: kindOf(prop, items),
      options: prop.enum ?? [],
      integer: prop.type === 'integer',
      itemFields: items?.properties
        ? buildFields(items.properties, defs, items.required)
        : [],
      default: prop.default,
      required: required.includes(key),
      nullable: Boolean(raw.anyOf?.some((p) => p.type === 'null')),
      minimum: prop.minimum,
      maximum: prop.maximum,
    };
  });
}

/** Turn a plugin config_model's JSON Schema into form field descriptions (keeping declaration order) */
export function schemaFields(schema: JsonSchema | null): SchemaField[] {
  if (!schema?.properties) return [];
  return buildFields(schema.properties, schema.$defs ?? {}, schema.required);
}

/**
 * Fill unsaved fields with schema defaults for the form's initial display. options is deep-copied:
 * the form mutates nested rows in place, and sharing objects with the saved options would break dirty detection.
 */
export function fillSchemaDefaults(
  fields: SchemaField[],
  options: Record<string, unknown>
): Record<string, unknown> {
  const result: Record<string, unknown> = JSON.parse(JSON.stringify(options));
  for (const field of fields) {
    if (!(field.key in result) && field.default !== undefined) {
      result[field.key] = JSON.parse(JSON.stringify(field.default));
    }
  }
  return result;
}
