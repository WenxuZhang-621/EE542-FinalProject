'use client';

import * as React from 'react';
import {
    Box,
    Container,
    LinearProgress,
    Stack,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableRow,
    Typography,
} from '@mui/material';
import { SectionCard } from '@/modules/po/components/bits';
import { BenchmarkReport } from '@/modules/po/components/BenchmarkReport';
import { api, type EvalRun } from '@/modules/po/api';

type Row = { m: string; model: string; where: string; emails: number; acc: number; sec: number; time?: string };

/** Where the model was served, from the endpoint extract/eval.py recorded with the run. */
function runsOn(r: EvalRun): string {
    const url = r.base_url ?? '';
    if (url === 'openai') return 'OpenAI API';
    if (!url) {
        // Runs recorded before M3 have no endpoint: tell them apart by label and model name.
        if (/ollama/i.test(r.label)) return 'Local (Ollama)';
        if (/local/i.test(r.label) || /gguf|q\d_k/i.test(r.model)) return 'Laptop (local model)';
        return /^(gpt-|o\d)/i.test(r.model) ? 'OpenAI API' : 'Not recorded';
    }
    if (/:11434/.test(url)) return 'Local (Ollama)';
    if (/localhost:8001|127\.0\.0\.1:8001/.test(url)) return 'AWS GPU + vLLM';
    if (/localhost|127\.0\.0\.1/.test(url)) return 'Local model server';
    try {
        return new URL(url).hostname;
    } catch {
        return url;
    }
}

function toRow(r: EvalRun): Row {
    return {
        m: r.label,
        model: r.model,
        where: runsOn(r),
        emails: r.n_emails,
        acc: r.overall,
        sec: Math.round(r.avg_seconds * 10) / 10,
        time: r.time,
    };
}

function Bar({ v }: { v: number | null }) {
    if (v === null) return <Typography color="text.disabled">—</Typography>;
    return (
        <Stack direction="row" spacing={1} alignItems="center">
            <LinearProgress variant="determinate" value={v * 100} sx={{ flex: 1, height: 6, borderRadius: 3, minWidth: 60 }} />
            <Typography variant="body2" fontWeight={700} sx={{ width: 40, textAlign: 'right' }}>
                {Math.round(v * 100)}%
            </Typography>
        </Stack>
    );
}

export default function EvaluationPage() {
    const [runs, setRuns] = React.useState<Row[] | null>(null);
    const [error, setError] = React.useState<string>();

    React.useEffect(() => {
        api.evalRuns()
            .then((rs) => setRuns(rs.map(toRow)))
            .catch((e) => setError((e as Error).message));
    }, []);

    const rows = runs ?? [];
    return (
        <Container maxWidth="lg" sx={{ pb: 5 }}>
            <Typography variant="h4" sx={{ mb: 2 }}>Evaluation</Typography>
            <BenchmarkReport />
            <SectionCard title="Extraction run history">
                <Typography color="text.secondary" sx={{ mb: 1 }}>
                    {error ? 'Run history could not be loaded.' : runs === null ? 'Loading run history…' : rows.length === 0
                        ? 'No additional extraction runs recorded on this installation.'
                        : 'Locally stored predictions, re-scored against the current gold answers.'}
                </Typography>
                <Box sx={{ overflowX: 'auto' }}>
                    <Table size="small">
                        <TableHead>
                            <TableRow>
                                {['Run', 'Model', 'Runs on', 'Test emails', 'Fields correct', 'Sec / email'].map((h) => (
                                    <TableCell key={h} sx={{ fontWeight: 700, color: 'text.secondary', whiteSpace: 'nowrap' }}>
                                        {h}
                                    </TableCell>
                                ))}
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {rows.map((r, i) => (
                                <TableRow key={`${r.m}-${r.time ?? i}`}>
                                    <TableCell sx={{ fontWeight: 800, whiteSpace: 'nowrap' }}>
                                        {r.m}
                                        {r.time && (
                                            <Typography variant="caption" color="text.secondary" display="block">
                                                {r.time.replace('T', ' ').slice(0, 16)}
                                            </Typography>
                                        )}
                                    </TableCell>
                                    <TableCell>{r.model}</TableCell>
                                    <TableCell>{r.where}</TableCell>
                                    <TableCell>{r.emails}</TableCell>
                                    <TableCell sx={{ minWidth: 140 }}>
                                        <Bar v={r.acc} />
                                    </TableCell>
                                    <TableCell>{r.sec}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </Box>
            </SectionCard>
        </Container>
    );
}
