import { Edge, Node } from 'reactflow';
import { describe, expect, test } from 'vitest';
import {
    EdgeData,
    InputId,
    NodeData,
    NodeSchema,
    OutputId,
    SchemaId,
} from '../../src/common/common-types';
import { optimizeChain } from '../../src/common/nodes/optimize';
import { PassthroughInfo, PassthroughMap } from '../../src/common/PassthroughMap';
import { SchemaMap } from '../../src/common/SchemaMap';
import {
    parseSourceHandle,
    parseTargetHandle,
    stringifySourceHandle,
    stringifyTargetHandle,
} from '../../src/common/util';

// A minimal version of the nodes of an ICC color workflow:
//   Load -> (skippable node) -> Save
// The skippable node has an image input and a profile input, and passes both through,
// like the Color Management node does.

const sid = (s: string) => s as SchemaId;
const iid = (n: number) => n as InputId;
const oid = (n: number) => n as OutputId;

// Node IDs are UUIDs (36 characters) in chaiNNer, and handles are parsed by their length.
const IDS = {
    load: '00000000-0000-4000-8000-00000000000a',
    mid: '00000000-0000-4000-8000-00000000000b',
    save: '00000000-0000-4000-8000-00000000000c',
} as const;
type Name = keyof typeof IDS;
const nameOf = (id: string): Name => {
    const found = (Object.keys(IDS) as Name[]).find((k) => IDS[k] === id);
    if (!found) throw new Error(`Unknown node ID ${id}`);
    return found;
};

const schema = (
    schemaId: string,
    inputs: { id: number; optional: boolean }[],
    outputs: number[],
    hasSideEffects = false
): NodeSchema =>
    ({
        schemaId: sid(schemaId),
        name: schemaId,
        kind: 'regularNode',
        hasSideEffects,
        inputs: inputs.map((i) => ({ id: iid(i.id), optional: i.optional, hasHandle: true })),
        outputs: outputs.map((id) => ({ id: oid(id), hasHandle: true })),
        iteratorInputs: [],
        iteratorOutputs: [],
    }) as unknown as NodeSchema;

const LOAD = schema('load', [], [0, 1]);
const SAVE = schema(
    'save',
    [
        { id: 0, optional: false },
        { id: 19, optional: true },
    ],
    [],
    true
);
// the profile input is optional (like Color Management)
const SKIPPABLE = schema(
    'skippable',
    [
        { id: 0, optional: false },
        { id: 1, optional: true },
    ],
    [0, 1]
);
// the second input is required
const SKIPPABLE_REQUIRED = schema(
    'skippable-required',
    [
        { id: 0, optional: false },
        { id: 1, optional: false },
    ],
    [0, 1]
);

const schemata = new SchemaMap([LOAD, SAVE, SKIPPABLE, SKIPPABLE_REQUIRED]);

const bothOutputs = new Map([
    [oid(0), iid(0)],
    [oid(1), iid(1)],
]);
const infos = new Map<SchemaId, PassthroughInfo>([
    [SKIPPABLE.schemaId, new PassthroughInfo(SKIPPABLE, bothOutputs)],
    [SKIPPABLE_REQUIRED.schemaId, new PassthroughInfo(SKIPPABLE_REQUIRED, bothOutputs)],
]);
const passthrough = {
    get: (schemaId: SchemaId) => infos.get(schemaId),
} as unknown as PassthroughMap;

const node = (name: Name, schemaId: string, isPassthrough = false): Node<NodeData> =>
    ({
        id: IDS[name],
        position: { x: 0, y: 0 },
        data: { id: IDS[name], schemaId: sid(schemaId), inputData: {}, isPassthrough },
    }) as unknown as Node<NodeData>;

const edge = (from: [Name, number], to: [Name, number]): Edge<EdgeData> =>
    ({
        id: `${from[0]}.${from[1]}->${to[0]}.${to[1]}`,
        source: IDS[from[0]],
        sourceHandle: stringifySourceHandle({ nodeId: IDS[from[0]], outputId: oid(from[1]) }),
        target: IDS[to[0]],
        targetHandle: stringifyTargetHandle({ nodeId: IDS[to[0]], inputId: iid(to[1]) }),
        data: {},
    }) as unknown as Edge<EdgeData>;

const describeEdges = (edges: readonly Edge<EdgeData>[]) =>
    edges
        .map((e) => {
            const s = parseSourceHandle(e.sourceHandle!);
            const t = parseTargetHandle(e.targetHandle!);
            return `${nameOf(s.nodeId)}.${s.outputId} -> ${nameOf(t.nodeId)}.${t.inputId}`;
        })
        .sort();
const nodeNames = (nodes: readonly Node<NodeData>[]) => nodes.map((n) => nameOf(n.id)).sort();

describe('skipping a node that passes an optional input through', () => {
    test('both inputs connected: the downstream edges come from the sources', () => {
        const nodes = [node('load', 'load'), node('mid', 'skippable', true), node('save', 'save')];
        const edges = [
            edge(['load', 0], ['mid', 0]),
            edge(['load', 1], ['mid', 1]),
            edge(['mid', 0], ['save', 0]),
            edge(['mid', 1], ['save', 19]),
        ];
        const result = optimizeChain(nodes, edges, schemata, passthrough);
        expect(nodeNames(result.nodes)).toEqual(['load', 'save']);
        expect(describeEdges(result.edges)).toEqual(['load.0 -> save.0', 'load.1 -> save.19']);
    });

    test('optional input NOT connected: the skipped node is removed and that edge is dropped', () => {
        const nodes = [node('load', 'load'), node('mid', 'skippable', true), node('save', 'save')];
        const edges = [
            edge(['load', 0], ['mid', 0]),
            // the profile input of the skipped node is not connected
            edge(['mid', 0], ['save', 0]),
            edge(['mid', 1], ['save', 19]),
        ];
        const result = optimizeChain(nodes, edges, schemata, passthrough);
        // the skipped node must not stay in the chain only to produce the profile
        expect(nodeNames(result.nodes)).toEqual(['load', 'save']);
        // the image passes through, and the profile input of Save has no connection
        expect(describeEdges(result.edges)).toEqual(['load.0 -> save.0']);
    });

    test('a node that is not skipped is left alone', () => {
        const nodes = [node('load', 'load'), node('mid', 'skippable', false), node('save', 'save')];
        const edges = [
            edge(['load', 0], ['mid', 0]),
            edge(['mid', 0], ['save', 0]),
            edge(['mid', 1], ['save', 19]),
        ];
        const result = optimizeChain(nodes, edges, schemata, passthrough);
        expect(nodeNames(result.nodes)).toEqual(['load', 'mid', 'save']);
        expect(describeEdges(result.edges)).toEqual([
            'load.0 -> mid.0',
            'mid.0 -> save.0',
            'mid.1 -> save.19',
        ]);
    });

    test('a REQUIRED input that is not connected keeps the previous behavior', () => {
        const nodes = [
            node('load', 'load'),
            node('mid', 'skippable-required', true),
            node('save', 'save'),
        ];
        const edges = [
            edge(['load', 0], ['mid', 0]),
            edge(['mid', 0], ['save', 0]),
            edge(['mid', 1], ['save', 19]),
        ];
        const result = optimizeChain(nodes, edges, schemata, passthrough);
        // The image still is passed through. The other edge is not touched, so the skipped
        // node stays in the chain (it is needed for it), together with its input.
        expect(describeEdges(result.edges)).toEqual([
            'load.0 -> mid.0',
            'load.0 -> save.0',
            'mid.1 -> save.19',
        ]);
        expect(nodeNames(result.nodes)).toEqual(['load', 'mid', 'save']);
    });
});
