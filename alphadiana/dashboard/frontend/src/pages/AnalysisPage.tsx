import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Alert, Button, Card, Checkbox, Collapse, Descriptions, Empty, Form, Image, Input, Select, Space, Spin, Table, Tabs, Tag, Typography } from 'antd';
import type { AnalysisJob, AnalysisOutputs, CreateAnalysisRequest, RunSummary } from '../types';
import { analysisDownloadUrl, analysisFileUrl, createAnalysis, getAnalysis, getAnalysisOutputs, listAnalyses, listRuns } from '../api';

const { Title, Paragraph, Text } = Typography;

function cell(value: unknown) {
  if (value === null || value === undefined) return <Text type="secondary">Unavailable</Text>;
  if (typeof value === 'object') return <span style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(value)}</span>;
  return String(value);
}

function DataTable({ rows }: { rows: Record<string, unknown>[] }) {
  if (rows.length === 0) return <Empty description="No applicable observations. See evidence coverage below." />;
  const fields = [...new Set(rows.flatMap(Object.keys))];
  return <Table
    size="small"
    dataSource={rows.map((row, index) => ({ ...row, _row: index }))}
    rowKey="_row"
    columns={fields.map((field) => ({ title: field, dataIndex: field, key: field, render: cell, width: 160 }))}
    scroll={{ x: Math.max(600, fields.length * 160) }}
    pagination={{ pageSize: 10, showSizeChanger: true }}
  />;
}

function missingLogprobs(coverage: Record<string, unknown>) {
  const runs = Object.entries(coverage)
    .filter(([key]) => key !== 'method')
    .map(([, value]) => value as Record<string, unknown>);
  return runs.length > 0 && runs.every((row) =>
    Number(row.missing_sidecars) > 0 && Array.isArray(row.sources) && row.sources.length === 0);
}

function unavailableReason(name: string, figure: string, analysis: AnalysisOutputs['report']['analyses'][string]) {
  if ((name === 'entropy' || name === 'request_entropy') && missingLogprobs(analysis.coverage)) {
    return {
      reason: 'Token probabilities (logprobs) were not saved for these runs.',
      next_step: 'Start a new run using a provider and harness that support logprob capture. Existing trajectories cannot recover these probabilities.',
    };
  }
  if (name === 'execution' && figure === 'entropy_tokens') {
    const samples = analysis.tables.samples ?? [];
    if (samples.length > 0 && samples.every((row) => row.entropy_nats == null)) {
      return {
        reason: 'The saved samples contain no token-entropy measurements.',
        next_step: 'Capture token logprobs and entropy measurements in a new run.',
      };
    }
  }
  const bins = analysis.tables.post_tool_bins ?? [];
  if (name === 'entropy' && figure === 'post_tool_entropy' && bins.length > 0) {
    const method = analysis.coverage.method as Record<string, unknown>;
    return {
      reason: `The recorded bins have fewer than ${method.min_observations} token observations each.`,
      next_step: 'Analyze more captured samples to meet the per-bin evidence threshold.',
    };
  }
  return {
    reason: 'The saved evidence does not contain observations for this figure.',
    next_step: 'Inspect its measurement table and evidence coverage below.',
  };
}

function OutputView({ jobId, outputs }: { jobId: string; outputs: AnalysisOutputs }) {
  const names = new Set(outputs.files.map((file) => file.name));
  const skippedNames = new Set(outputs.skipped.map((entry) => entry.figure));
  const figures = Object.entries(outputs.report.analyses).flatMap(([name, analysis]) =>
    analysis.figures.map((figure) => ({ name, analysis, figure })));
  const generatedCount = figures.filter(({ name, figure }) => !skippedNames.has(`${name}-${figure.name}`)).length;
  const skippedEntropyOnly = outputs.skipped.length > 0 && outputs.skipped.every((entry) =>
    figures.some(({ name, figure }) => `${name}-${figure.name}` === entry.figure &&
      (name === 'entropy' || name === 'request_entropy' || (name === 'execution' && figure.name === 'entropy_tokens'))));
  const entropyCoverage = outputs.report.analyses.request_entropy?.coverage;
  const noSavedLogprobs = missingLogprobs(entropyCoverage ?? {});
  return <Card title="Analysis outputs" extra={<Button href={analysisDownloadUrl(jobId)}>Download all outputs (ZIP)</Button>}>
    <Paragraph>{generatedCount} figures generated{outputs.skipped.length > 0 ? ` · ${outputs.skipped.length} unavailable` : ''}</Paragraph>
    {skippedEntropyOnly && noSavedLogprobs && <Alert
      type="info" showIcon style={{ marginBottom: 16 }}
      title="Entropy requires token probabilities that these runs did not save"
      description={<>Available performance and resource results are shown below. To generate entropy figures, start a new run with supported logprob capture. <a href="https://github.com/tmlr-group/AlphaDiana/blob/main/docs/architecture/observability.md" target="_blank" rel="noreferrer">Logprob capture setup</a></>}
    />}
    <Tabs items={Object.entries(outputs.report.analyses).map(([name, analysis]) => ({
      key: name,
      label: name.replaceAll('_', ' '),
      children: <Space orientation="vertical" size="large" style={{ width: '100%' }}>
        {analysis.figures.filter((figure) => !skippedNames.has(`${name}-${figure.name}`)).map((figure) => {
          const stem = `${name}-${figure.name}`;
          const preview = ['png', 'svg'].map((format) => `${stem}.${format}`).find((file) => names.has(file));
          const files = outputs.files.filter((file) => ['png', 'svg', 'pdf'].some((format) => file.name === `${stem}.${format}`));
          return <Card key={figure.name} size="small" title={figure.title}>
            {preview && <Image src={analysisFileUrl(jobId, preview)} alt={figure.title} style={{ maxHeight: 420, objectFit: 'contain' }} />}
            {!preview && files.length > 0 && <Paragraph>Download the PDF to view this figure.</Paragraph>}
            <Space wrap>{files.map((file) => <a key={file.name} href={analysisFileUrl(jobId, file.name, true)}>Download {file.name.split('.').pop()?.toUpperCase()}</a>)}</Space>
          </Card>;
        })}
        {analysis.figures.length > 0 && analysis.figures.every((figure) => skippedNames.has(`${name}-${figure.name}`)) && <Empty
          description={<><Paragraph>No figures generated for this analysis.</Paragraph><Text>{unavailableReason(name, analysis.figures[0].name, analysis).reason}</Text></>}
        />}
        {analysis.figures.some((figure) => skippedNames.has(`${name}-${figure.name}`)) && <Collapse items={[{
          key: 'unavailable',
          label: `Unavailable figures (${analysis.figures.filter((figure) => skippedNames.has(`${name}-${figure.name}`)).length}) — reasons and next steps`,
          children: <DataTable rows={analysis.figures.filter((figure) => skippedNames.has(`${name}-${figure.name}`)).map((figure) => ({
            figure: figure.title, ...unavailableReason(name, figure.name, analysis),
          }))} />,
        }]} />}
        <Collapse items={Object.entries(analysis.tables).map(([table, rows]) => ({
          key: table, label: `${table.replaceAll('_', ' ')} (${rows.length} rows)`, children: <DataTable rows={rows} />,
        }))} />
        <Card size="small" title="Evidence coverage and method">
          <DataTable rows={Object.entries(analysis.coverage).filter(([source]) => source !== 'method').map(([source, values]) => ({
            source, ...(typeof values === 'object' && values !== null ? values : { detail: values }),
          }))} />
          {typeof analysis.coverage.method === 'object' && analysis.coverage.method !== null && <Descriptions
            bordered size="small" column={1} style={{ marginTop: 16 }}
            items={Object.entries(analysis.coverage.method).map(([key, value]) => ({ key, label: key.replaceAll('_', ' '), children: cell(value) }))}
          />}
        </Card>
      </Space>,
    }))} />
    <Collapse style={{ marginTop: 20 }} items={[
      { key: 'files', label: 'All generated files and measured tables', children: <Space orientation="vertical">{outputs.files.map((file) => <a key={file.name} href={analysisFileUrl(jobId, file.name, true)}>{file.name} ({Math.ceil(file.size_bytes / 1024)} KB)</a>)}</Space> },
      { key: 'sources', label: 'Input provenance', children: <DataTable rows={outputs.report.sources} /> },
      { key: 'skipped', label: `Skipped figures (${outputs.skipped.length})`, children: <DataTable rows={outputs.skipped} /> },
    ]} />
  </Card>;
}

export default function AnalysisPage() {
  const [params, setParams] = useSearchParams();
  const jobId = params.get('job') ?? '';
  const [form] = Form.useForm<CreateAnalysisRequest>();
  const judge = Form.useWatch('judge', form);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [jobs, setJobs] = useState<AnalysisJob[]>([]);
  const [job, setJob] = useState<AnalysisJob | null>(null);
  const [outputs, setOutputs] = useState<{ jobId: string; data: AnalysisOutputs } | null>(null);
  const [error, setError] = useState('');
  const [pollError, setPollError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const busy = jobs.some((item) => item.status === 'pending' || item.status === 'running');

  useEffect(() => {
    let active = true;
    listRuns().then((values) => { if (active) setRuns(values); }).catch((e: Error) => { if (active) setError(e.message); });
    listAnalyses().then((values) => { if (active) setJobs(values); }).catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!busy) return;
    let active = true;
    const timer = setInterval(() => {
      listAnalyses().then((values) => { if (active) setJobs(values); }).catch((e: Error) => { if (active) setError(e.message); });
    }, 2000);
    return () => { active = false; clearInterval(timer); };
  }, [busy]);

  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const value = await getAnalysis(jobId);
        if (!active) return;
        setJob(value);
        setPollError('');
        setJobs((previous) => [value, ...previous.filter((item) => item.job_id !== value.job_id)]);
        if (value.status === 'completed') {
          const data = await getAnalysisOutputs(jobId);
          if (active) setOutputs({ jobId, data });
        } else if (value.status === 'pending' || value.status === 'running') {
          timer = setTimeout(refresh, 2000);
        }
      } catch (e) {
        if (active) {
          setPollError(e instanceof Error ? e.message : 'Could not retrieve analysis');
          timer = setTimeout(refresh, 5000);
        }
      }
    }
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [jobId]);

  const submit = async (values: CreateAnalysisRequest) => {
    setSubmitting(true);
    setError('');
    try {
      const created = await createAnalysis({
        run_ids: values.run_ids,
        formats: values.formats,
        judge: values.judge,
        ...(values.judge ? { model: values.model?.trim() || undefined, base_url: values.base_url?.trim() || undefined } : {}),
      });
      setParams({ job: created.job_id });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Analysis submission failed');
    } finally {
      setSubmitting(false);
    }
  };
  const selectedJob = job?.job_id === jobId ? job : null;

  return <Space orientation="vertical" size="large" style={{ width: '100%', maxWidth: 1400, margin: '0 auto', display: 'flex' }}>
    <div><Title level={2} style={{ marginBottom: 8 }}>Analyze saved runs</Title>
      <Paragraph>Compare performance, reliability, resource use, and available entropy evidence. Choose completed saved runs for a stable comparison.</Paragraph></div>
    {error && <Alert type="error" showIcon title="Analysis request could not be completed" description={error} />}
    <Card title="New analysis">
      {runs.length === 0 && <Alert style={{ marginBottom: 16 }} type="info" title="No saved runs loaded" description="Create an evaluation first, or check the configured results directory and any load error above." />}
      <Form form={form} layout="vertical" initialValues={{ run_ids: params.getAll('run'), formats: ['png', 'svg'], judge: false }} onFinish={submit}>
        <Form.Item name="run_ids" label="Saved runs" rules={[{ required: true, type: 'array', min: 1, message: 'Select at least one saved run' }]}>
          <Select mode="multiple" showSearch optionFilterProp="label" placeholder="Select saved runs" options={runs.map((run) => ({ value: run.run_id, label: `${run.run_id} · ${run.benchmark || 'saved run'}` }))} />
        </Form.Item>
        <Form.Item name="formats" label="Figure formats" rules={[{ required: true, type: 'array', min: 1, message: 'Select at least one figure format' }]}>
          <Checkbox.Group options={['png', 'svg', 'pdf'].map((value) => ({ value, label: value.toUpperCase() }))} />
        </Form.Item>
        <Form.Item name="judge" valuePropName="checked"><Checkbox>Generate model-based action and failure annotations (opt in)</Checkbox></Form.Item>
        {judge && <>
          <Alert type="warning" showIcon style={{ marginBottom: 16 }} title="Annotations send saved evidence to the configured judge service and may incur API charges." description="The server uses ANALYSIS_MODEL, ANALYSIS_BASE_URL and ANALYSIS_API_KEY, with the Python API's OpenAI fallbacks. Credentials stay on the server." />
          <Form.Item name="model" label="Judge model (optional override)"><Input placeholder="Use server configuration" /></Form.Item>
          <Form.Item name="base_url" label="Judge API base URL (optional override)"><Input placeholder="Use server configuration" /></Form.Item>
        </>}
        <Button type="primary" htmlType="submit" loading={submitting} disabled={busy}>Start analysis</Button>
        {busy && <Text style={{ marginLeft: 12 }}>An analysis is active. It will finish before another can start.</Text>}
      </Form>
    </Card>
    <Card title="Analysis history">
      <Select style={{ width: '100%' }} placeholder="Open an analysis" value={jobId || undefined} onChange={(value) => setParams({ job: value })} options={jobs.map((item) => ({ value: item.job_id, label: `${new Date(item.created_at).toLocaleString()} · ${item.request.run_ids.join(', ')} · ${item.status}` }))} />
      {pollError && <Alert style={{ marginTop: 16 }} type="error" title="Could not load analysis status or outputs" description={pollError} />}
      {jobId && !selectedJob && !pollError && <Spin style={{ marginTop: 16 }} />}
      {selectedJob && <div style={{ marginTop: 16 }}>
        <Tag color={selectedJob.status === 'completed' ? 'green' : selectedJob.status === 'failed' || selectedJob.status === 'interrupted' ? 'red' : 'blue'}>{selectedJob.status}</Tag>
        <Text>{selectedJob.phase !== selectedJob.status ? `${selectedJob.phase} · ` : ''}{selectedJob.request.run_ids.join(', ')}</Text>
        {(selectedJob.status === 'running' || selectedJob.status === 'pending') && <Spin size="small" style={{ marginLeft: 12 }} />}
        {selectedJob.error && <Alert style={{ marginTop: 12 }} type="error" showIcon title="Analysis did not produce completed outputs" description={selectedJob.error} />}
      </div>}
    </Card>
    {selectedJob?.status === 'completed' && outputs?.jobId === jobId && <OutputView jobId={jobId} outputs={outputs.data} />}
  </Space>;
}
