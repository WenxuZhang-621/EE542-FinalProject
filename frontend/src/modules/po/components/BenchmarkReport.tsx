'use client';

import * as React from 'react';
import { Box, Link, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { api, type EvaluationSummary } from '../api';
import { SectionCard } from './bits';

const percent = (value: number | null) => value === null ? '—' : `${(value * 100).toFixed(0)}%`;
const columns = ['Run', 'Model', 'Fields correct', 'Seconds / email', 'Emails / minute', 'Est. USD / 1,000'];

export function BenchmarkReport() {
    const [report, setReport] = React.useState<EvaluationSummary>();
    const [failed, setFailed] = React.useState(false);
    const [volume, setVolume] = React.useState('100');
    const [review, setReview] = React.useState('1');
    React.useEffect(() => {
        api.evaluationSummary().then(setReport).catch(() => setFailed(true));
    }, []);
    if (!report) return <Typography sx={{ mb: 2 }}>{failed ? 'Benchmark evidence could not be loaded.' : 'Loading benchmark evidence…'}</Typography>;

    const { exceptions: e, buyer_ratings: ratings, pricing, comparison } = report;
    const valid = volume.trim() !== '' && review.trim() !== '' && Number.isSafeInteger(Number(volume)) &&
        Number(volume) >= 0 && Number.isFinite(Number(review)) && Number(review) >= 0;
    const hours = Number(volume) * (4 - Number(review)) / 60;
    const apiRun = comparison.find(r => r.provider === 'api');
    return (
        <Stack spacing={2} sx={{ mb: 2 }}>
            <SectionCard title="GPU and API comparison">
                <Typography variant="body2" color="text.secondary">{report.comparison_source}</Typography>
                <Box sx={{ overflowX: 'auto', mt: 1 }}>
                    <Table size="small" aria-label="Provider benchmarks">
                        <TableHead><TableRow>{columns.map(c => <TableCell key={c}>{c}</TableCell>)}</TableRow></TableHead>
                        <TableBody>{comparison.map(r => (
                            <TableRow key={r.label}>
                                <TableCell sx={{ fontWeight: 700 }}>{r.label}</TableCell><TableCell>{r.model}</TableCell>
                                <TableCell>{(100 * r.accuracy).toFixed(1)}%</TableCell><TableCell>{r.seconds_per_email.toFixed(1)}</TableCell>
                                <TableCell>{r.per_minute.toFixed(1)}</TableCell>
                                <TableCell>{r.usd_per_thousand === null ? 'Unavailable' : '$' + r.usd_per_thousand.toFixed(2)}</TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                </Box>
                <Typography variant="body2" sx={{ mt: 2 }}>
                    Serial throughput is derived from elapsed time. GPU compute assumes continuous processing at ${pricing.gpu_hour.toFixed(2)}/hour and excludes idle time and storage.
                </Typography>
                <Typography variant="body2" color="text.secondary">
                    {apiRun?.tokens ? `${apiRun.cost_basis}: ${apiRun.tokens.input.toLocaleString('en-US')} input and ${apiRun.tokens.output.toLocaleString('en-US')} output tokens across ${apiRun.emails} emails. ` : 'Token usage unavailable. '}
                    Standard rates per million tokens are ${pricing.input_million.toFixed(2)} input and ${pricing.output_million.toFixed(2)} output. <Link href={pricing.api_source}>Model pricing</Link>
                </Typography>
            </SectionCard>
            <SectionCard title="M4 exception detection">
                <Typography variant="body2" color="text.secondary">{e.emails} synthetic emails · {e.orders} purchase orders · {e.model}</Typography>
                <Stack direction="row" flexWrap="wrap" columnGap={6} rowGap={2} sx={{ mt: 1 }}>
                    {[[percent(e.recall), 'Recall'], [percent(e.precision), 'Precision'], [`${e.detected} / ${e.expected}`, 'Expected alerts caught'], [String(e.false_alarms), 'False alarms']].map(([value, label]) =>
                        <Box key={label}><Typography variant="h5" color="primary.main" fontWeight={700}>{value}</Typography><Typography variant="body2">{label}</Typography></Box>)}
                </Stack>
            </SectionCard>
            <SectionCard title="Weekly buyer time estimate">
                <Stack direction={{ xs: 'column', sm: 'row' }} gap={3} alignItems={{ sm: 'center' }} sx={{ mt: 1 }}>
                    <TextField size="small" type="number" label="Emails per week" value={volume} onChange={e => setVolume(e.target.value)} slotProps={{ htmlInput: { min: 0, step: 1 } }} />
                    <TextField size="small" type="number" label="Review minutes per email" value={review} onChange={e => setReview(e.target.value)} slotProps={{ htmlInput: { min: 0, step: 0.25 } }} />
                    <Typography variant="h5" fontWeight={700} color="primary.main" aria-live="polite">{valid && Number.isFinite(hours) ? `${Math.abs(hours).toLocaleString('en-US', {maximumFractionDigits: 2})} ${Math.abs(hours) === 1 ? 'hour' : 'hours'} ${hours < 0 ? 'added' : 'saved'}` : 'Enter valid inputs'}</Typography>
                </Stack>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>Planning scenario with a four-minute manual baseline. Review time includes checking and acting on the result. Actual buyer time savings have not been measured.</Typography>
            </SectionCard>
            <SectionCard title="Buyer draft ratings">
                <Typography>{ratings.mean === null ? 'Awaiting buyer feedback' : `${ratings.mean.toFixed(1)} / 5 across ${ratings.count} ratings`}</Typography>
            </SectionCard>
        </Stack>
    );
}
