import React from 'react';
import {Composition} from 'remotion';
import {Board, BoardProps} from './Board';

const kit = (shirt: string) => ({shirt, sleeve: shirt, shorts: '#fff7ee', sock: shirt, line: '#222', text: '#fff7ee'});
const empty: BoardProps = {frames: 30, dur: 1, bpm: 126, drop: null, goal: false, words: [], face: null, audio: null, scene: {t0: 0, fps: 1, players: [], ball: [[0, 20, 0], [0, 20, 0]]}, kits: {att: kit('#d3202c'), def: kit('#2a52c9'), gkAtt: kit('#3fae6a'), gkDef: kit('#e9d84a')}, match: [0], goalAt: 0, cam: [[0, 20, 50, 36, 0]], cuts: [], show: [], acts: [], score: null, credit: '', cta: null};
// Length and content come from the props file, so one composition covers every episode.
export const Root: React.FC = () => <Composition id="Board" component={Board as React.FC<any>} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={empty} calculateMetadata={({props}) => ({durationInFrames: (props as BoardProps).frames})} />;
