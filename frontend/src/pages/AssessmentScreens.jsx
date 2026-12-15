import { useEffect, useState } from "react";
import { ArrowLeft, ClipboardList, Plus, Trash2 } from "lucide-react";
import { Drawer } from "../components/Drawer.jsx";

const inputClass =
  "mt-1 min-h-10 w-full border border-hub-line bg-white px-3 text-sm text-hub-ink";
const primaryClass =
  "inline-flex min-h-10 items-center justify-center gap-2 bg-hub-purple px-4 text-sm font-semibold text-white hover:bg-hub-purple-dark disabled:opacity-50";
const secondaryClass =
  "inline-flex min-h-10 items-center justify-center gap-2 border border-hub-line bg-white px-4 text-sm font-semibold hover:bg-[#f5f3f6] disabled:opacity-50";
const assessmentTypeLabels = { QUIZ: "Quiz", EXAM: "Examination", THEORY: "Theory (legacy)" };

function Field({ label, children }) {
  return (
    <label className="block text-xs font-semibold text-hub-muted">
      {label}
      {children}
    </label>
  );
}

function ErrorMessage({ message }) {
  return message ? (
    <p
      role="alert"
      className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
    >
      {message}
    </p>
  ) : null;
}

export function AssessmentManager({ snapshot, user, busy, onAction, initialAssessment = null }) {
  const [editingAssessment, setEditingAssessment] = useState(initialAssessment);
  const [legacyVersion, setLegacyVersion] = useState(null);
  const [reviewId, setReviewId] = useState(null);
  const [error, setError] = useState("");
  const cohorts = snapshot.cohorts.filter(
    (cohort) =>
      user.application_role === "SUPER_ADMIN" ||
      (user.application_role === "INSTRUCTOR"
        ? cohort.instructor === user.id
        : cohort.branch === user.branch),
  );
  const assessments = snapshot.assessments.filter(
    (assessment) =>
      user.application_role === "SUPER_ADMIN" ||
      (user.application_role === "INSTRUCTOR"
        ? cohorts.some((cohort) => cohort.id === assessment.cohort)
        : assessment.branch === user.branch),
  );
  const review = assessments.find((assessment) => assessment.id === reviewId);

  async function act(method, ...args) {
    setError("");
    try {
      return await onAction(method, ...args);
    } catch (failure) {
      setError(failure.message);
      return false;
    }
  }

  const editor = editingAssessment && (
      <Drawer title={editingAssessment.id ? "Edit assessment" : "New assessment"} wide busy={busy} onClose={() => { setEditingAssessment(null); setError(""); }}>
      {(close) =>
      <div className="p-4 sm:p-6">
      <AssessmentEditor
        assessment={editingAssessment}
        cohorts={cohorts}
        sessions={snapshot.sessions}
        user={user}
        busy={busy}
        error={error}
        onCancel={close}
        onCreateQuestion={async (value, branch, cohort) => {
          const existingIds = new Set(snapshot.questions.map((question) => question.id));
          const updated = await act("saveQuestion", { ...value, branch, ...(cohort ? { cohort } : {}) });
          if (!updated) return null;
          return updated.questions.find((question) => !existingIds.has(question.id)) ?? null;
        }}
        onSave={async (value) => {
          if (await act("saveAssessment", value)) close();
        }}
      />
      </div>}
      </Drawer>
    );
  if (review) {
    const attempts = snapshot.attempts.filter(
      (attempt) => attempt.assessment === review.id,
    );
    return (
      <div className="space-y-5">
        <button
          type="button"
          className="flex items-center gap-2 text-sm font-semibold text-hub-purple"
          onClick={() => {
            setReviewId(null);
            setError("");
          }}
        >
          <ArrowLeft size={16} />
          Assessments
        </button>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">{review.title}</h1>
            <p className="mt-1 text-sm text-hub-muted">
              {review.results_released
                ? "Results released"
                : "Results awaiting release"}
            </p>
          </div>
          <button
            type="button"
            disabled={busy || review.results_released}
            className={primaryClass}
            onClick={() => act("releaseAssessment", review.id)}
          >
            Release results
          </button>
        </div>
        <ErrorMessage message={error} />
        <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
          {attempts.length ? (
            attempts.map((attempt) => {
              const student = snapshot.users.find(
                (item) => item.id === attempt.student,
              );
              return (
                <details key={attempt.id} className="p-4 text-sm">
                  <summary className="flex cursor-pointer flex-wrap justify-between gap-3">
                    <span>
                      <span className="block font-semibold">
                        {student
                          ? `${student.first_name} ${student.last_name}`
                          : "Student"}
                      </span>
                      <span className="mt-1 block text-xs text-hub-muted">
                        Attempt {attempt.attempt_number} ·{" "}
                        {attempt.status.replaceAll("_", " ")}
                      </span>
                    </span>
                    <span className="font-semibold">
                      {attempt.score == null
                        ? "In progress"
                        : `${attempt.score} / ${attempt.max_score}`}
                    </span>
                  </summary>
                  {attempt.status !== "IN_PROGRESS" &&
                    review.questions.map((question) => {
                      const answer = attempt.answer_details?.find((item) => item.assessment_question === question.assessment_question_id);
                      return <div key={question.id} className="mt-4 border-t border-hub-line pt-3">
                        <p className="font-semibold">{question.prompt}</p>
                        {question.question_type === "WRITTEN" ? <WrittenAnswerReview answer={answer} question={question} busy={busy} onOverride={(input) => act("overrideAssessmentAnswer", review.id, attempt.id, answer.id, input)} /> : <>
                          <p className="mt-1">Selected: {question.options.filter((option) => (attempt.answers[question.id] ?? []).includes(option.id)).map((option) => option.text).join(", ") || "No answer"}</p>
                          <p className="mt-1">Correct: {question.options.filter((option) => question.correct_option_ids.includes(option.id)).map((option) => option.text).join(", ")}</p>
                        </>}
                      </div>;
                    })}
                </details>
              );
            })
          ) : (
            <p className="p-5 text-sm text-hub-muted">No attempts yet.</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Assessments</h1>
          <p className="mt-1 text-sm text-hub-muted">
            Quizzes and examinations
          </p>
        </div>
        <button
          type="button"
          className={primaryClass}
          onClick={() => {
            setError("");
            setEditingAssessment({});
          }}
        >
          <Plus size={16} />
          New assessment
        </button>
      </div>
      <ErrorMessage message={error} />
      {editor}
      {legacyVersion && <Drawer title="New assessment version" busy={busy} onClose={() => { setLegacyVersion(null); setError(""); }}>{(close) => <form className="space-y-4 p-4 sm:p-6" onSubmit={async (event) => { event.preventDefault(); const type = new FormData(event.currentTarget).get("assessment_type"); if (await act("cloneAssessment", legacyVersion.id, type)) close(); }}>
        <ErrorMessage message={error} />
        <label className="block text-sm font-medium">Assessment type<select className={inputClass} name="assessment_type" defaultValue="" required><option value="">Choose a type</option><option value="QUIZ">Quiz</option><option value="EXAM">Examination</option></select></label>
        <div className="flex justify-end gap-2 border-t border-hub-line pt-4"><button type="button" className={secondaryClass} onClick={close}>Cancel</button><button type="submit" className={primaryClass} disabled={busy}>Create version</button></div>
      </form>}</Drawer>}
      <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
          {assessments.length ? (
            assessments.map((assessment) => (
              <div
                key={assessment.id}
                className="flex flex-wrap items-center justify-between gap-4 p-4"
              >
                <div>
                  <p className="text-sm font-semibold">{assessment.title}</p>
                  <p className="mt-1 text-xs text-hub-muted">
                    {cohorts.find((cohort) => cohort.id === assessment.cohort)
                      ?.name ?? "Cohort unavailable"}{" "}
                    ·{" "}
                    {assessmentTypeLabels[assessment.assessment_type] ?? "Assessment"}{" "}
                    · {assessment.status === "DRAFT" ? "Draft" : "Published"} ·{" "}
                    {assessment.questions.length} questions
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {assessment.status === "DRAFT" ? (
                    <>
                      <button
                        type="button"
                        className={secondaryClass}
                        onClick={() => setEditingAssessment(assessment)}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={busy || assessment.assessment_type === "THEORY"}
                        title={assessment.assessment_type === "THEORY" ? "Edit this draft and choose Quiz or Examination before publishing." : undefined}
                        className={primaryClass}
                        onClick={() => act("publishAssessment", assessment.id)}
                      >
                        Publish
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        className={secondaryClass}
                        onClick={() => setReviewId(assessment.id)}
                      >
                        Review results
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        className={secondaryClass}
                        onClick={() => { if (assessment.assessment_type === "THEORY") { setError(""); setLegacyVersion(assessment); } else act("cloneAssessment", assessment.id); }}
                      >
                        New version
                      </button>
                      <button
                        type="button"
                        disabled={busy || assessment.attempt_count > 0}
                        aria-describedby={assessment.attempt_count > 0 ? `assessment-unpublish-help-${assessment.id}` : undefined}
                        className={secondaryClass}
                        onClick={() => act("unpublishAssessment", assessment.id)}
                      >
                        Unpublish
                      </button>
                      {assessment.attempt_count > 0 && (
                        <span id={`assessment-unpublish-help-${assessment.id}`} className="self-center text-xs text-hub-muted">
                          Unavailable after an attempt starts
                        </span>
                      )}
                    </>
                  )}
                </div>
              </div>
            ))
          ) : (
            <p className="p-5 text-sm text-hub-muted">No assessments yet.</p>
          )}
      </div>
    </div>
  );
}

function WrittenAnswerReview({ answer, question, busy, onOverride }) {
  const [points, setPoints] = useState(() => answer?.points_awarded ?? "");
  const [reason, setReason] = useState("");
  if (!answer) return <p className="mt-2 text-sm text-hub-muted">No answer recorded.</p>;
  return <div className="mt-2 space-y-3">
    <p className="whitespace-pre-wrap text-sm">{answer.text_answer || "No answer provided."}</p>
    <p className="text-xs text-hub-muted">Automatic score: {answer.automatic_points ?? "Not available"} / {question.points} · Current score: {answer.points_awarded} / {question.points}</p>
    <ul className="divide-y divide-hub-line border-y border-hub-line">{(answer.rubric_results ?? []).map((criterion, index) => <li key={index} className="flex flex-wrap justify-between gap-2 py-2 text-xs"><span>{criterion.phrase}</span><span className="font-semibold">{criterion.matched ? "Matched" : "Not matched"} · Weight {criterion.weight}</span></li>)}</ul>
    <form className="grid gap-3 sm:grid-cols-[120px_minmax(0,1fr)_auto] sm:items-end" onSubmit={async (event) => { event.preventDefault(); const result = await onOverride({ new_points: points, reason }); if (result) setReason(""); }}>
      <label className="text-xs font-semibold text-hub-muted">Score<input className={inputClass} type="number" min="0" max={question.points} step="0.01" required value={points} onChange={(event) => setPoints(event.target.value)} /></label>
      <label className="text-xs font-semibold text-hub-muted">Reason<input className={inputClass} maxLength={1000} required value={reason} onChange={(event) => setReason(event.target.value)} /></label>
      <button type="submit" disabled={busy} className={secondaryClass}>Update score</button>
    </form>
    {(answer.overrides ?? []).length > 0 && <div><h3 className="text-xs font-semibold text-hub-muted">Score history</h3><ul className="mt-1 space-y-1">{answer.overrides.map((entry, index) => <li key={index} className="text-xs text-hub-muted">{entry.previous_points} to {entry.new_points} · {entry.changed_by} · {new Date(entry.created_at).toLocaleString()} · {entry.reason}</li>)}</ul></div>}
  </div>
}

function QuestionEditor({
  user,
  busy,
  error,
  branchId = null,
  onCancel,
  onSave,
}) {
  const [form, setForm] = useState({
    question_type: "SINGLE",
    prompt: "",
    explanation: "",
    options: [
      { text: "", is_correct: false },
      { text: "", is_correct: false },
    ],
    rubric: [{ phrase: "", weight: "1" }],
    branch: branchId ?? user.branch ?? "",
  });
  function updateOption(index, values) {
    setForm((current) => ({
      ...current,
      options: current.options.map((option, position) =>
        position === index
          ? { ...option, ...values }
          : values.is_correct && current.question_type === "SINGLE"
            ? { ...option, is_correct: false }
            : option,
      ),
    }));
  }
  return (
    <form
      className="max-w-3xl space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        onSave({ ...form, options: form.question_type === "WRITTEN" ? [] : form.options, rubric: form.question_type === "WRITTEN" ? form.rubric : [] });
      }}
    >
      <button
        type="button"
        onClick={onCancel}
        className="flex items-center gap-2 text-sm font-semibold text-hub-purple"
      >
        <ArrowLeft size={16} />
        Assessment
      </button>
      <h1 className="text-2xl font-semibold">
        Add question to assessment
      </h1>
      <ErrorMessage message={error} />
      <div className="space-y-4 border-y border-hub-line bg-white p-5">
        <Field label="Question">
          <textarea
            required
            className={`${inputClass} py-2`}
            rows="3"
            value={form.prompt}
            onChange={(event) =>
              setForm({ ...form, prompt: event.target.value })
            }
          />
        </Field>
        <Field label="Answer type">
          <select
            className={inputClass}
            value={form.question_type}
            onChange={(event) =>
              setForm({
                ...form,
                question_type: event.target.value,
                options: form.options.map((option) => ({
                  ...option,
                  is_correct: false,
                })),
              })
            }
          >
            <option value="SINGLE">Single answer</option>
            <option value="MULTIPLE">Multiple answers</option>
            <option value="WRITTEN">Theory (written answer)</option>
          </select>
        </Field>
        {form.question_type === "WRITTEN" ? <fieldset>
          <legend className="text-xs font-semibold text-hub-muted">Weighted rubric phrases</legend>
          <div className="mt-2 space-y-3">
            {form.rubric.map((criterion, index) => <div key={index} className="grid grid-cols-[minmax(0,1fr)_90px_40px] items-end gap-2">
              <label className="text-xs font-semibold text-hub-muted">Phrase {index + 1}<input required maxLength={200} aria-label={`Rubric phrase ${index + 1}`} className={inputClass} value={criterion.phrase} onChange={(event) => setForm((current) => ({ ...current, rubric: current.rubric.map((item, position) => position === index ? { ...item, phrase: event.target.value } : item) }))} /></label>
              <label className="text-xs font-semibold text-hub-muted">Weight<input required type="number" min="0.01" max="99999.99" step="0.01" aria-label={`Rubric weight ${index + 1}`} className={inputClass} value={criterion.weight} onChange={(event) => setForm((current) => ({ ...current, rubric: current.rubric.map((item, position) => position === index ? { ...item, weight: event.target.value } : item) }))} /></label>
              <button type="button" title="Remove phrase" aria-label={`Remove rubric phrase ${index + 1}`} disabled={form.rubric.length <= 1} onClick={() => setForm((current) => ({ ...current, rubric: current.rubric.filter((_, position) => position !== index) }))} className="grid size-10 place-items-center text-hub-muted disabled:opacity-30"><Trash2 size={16} aria-hidden="true" /></button>
            </div>)}
          </div>
          <button type="button" disabled={form.rubric.length >= 40} className="mt-3 text-sm font-semibold text-hub-purple disabled:opacity-50" onClick={() => setForm((current) => ({ ...current, rubric: [...current.rubric, { phrase: "", weight: "1" }] }))}>+ Add phrase</button>
        </fieldset> : <fieldset>
          <legend className="text-xs font-semibold text-hub-muted">
            Answer options and correct answers
          </legend>
          <div className="mt-2 space-y-2">
            {form.options.map((option, index) => (
              <div key={index} className="flex items-center gap-2">
                <input
                  aria-label={`Correct option ${index + 1}`}
                  type={form.question_type === "SINGLE" ? "radio" : "checkbox"}
                  name={form.question_type === "SINGLE" ? "correct" : undefined}
                  checked={option.is_correct}
                  onChange={(event) =>
                    updateOption(index, { is_correct: event.target.checked })
                  }
                />
                <input
                  required
                  aria-label={`Option ${index + 1}`}
                  className={inputClass}
                  value={option.text}
                  onChange={(event) =>
                    updateOption(index, { text: event.target.value })
                  }
                />
                <button
                  type="button"
                  title="Remove option"
                  aria-label={`Remove option ${index + 1}`}
                  disabled={form.options.length <= 2}
                  onClick={() =>
                    setForm({
                      ...form,
                      options: form.options.filter(
                        (_, position) => position !== index,
                      ),
                    })
                  }
                  className="grid size-10 shrink-0 place-items-center text-hub-muted disabled:opacity-30"
                >
                  <Trash2 size={16} />
                </button>
              </div>
            ))}
          </div>
          <button
            type="button"
            className="mt-3 text-sm font-semibold text-hub-purple"
            onClick={() =>
              setForm({
                ...form,
                options: [...form.options, { text: "", is_correct: false }],
              })
            }
          >
            + Add option
          </button>
        </fieldset>}
        <Field label="Explanation (optional)">
          <textarea
            className={`${inputClass} py-2`}
            rows="2"
            value={form.explanation}
            onChange={(event) =>
              setForm({ ...form, explanation: event.target.value })
            }
          />
        </Field>
      </div>
      <div className="flex gap-2">
        <button className={primaryClass} disabled={busy}>
          Save question
        </button>
        <button type="button" className={secondaryClass} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function AssessmentEditor({
  assessment,
  cohorts,
  sessions,
  user,
  busy,
  error,
  onCancel,
  onCreateQuestion,
  onSave,
}) {
  const [addingQuestion, setAddingQuestion] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    cohort: cohorts[0]?.id ?? "",
    curriculum_topic: null,
    assessment_type: "QUIZ",
    timing_mode: "WHOLE",
    duration_seconds: 600,
    attempt_limit: 1,
    deadline_at: "",
    ...assessment,
    questions: assessment.question_details?.map((item) => ({
      id: item.question,
      prompt: item.prompt,
      question_type: item.question_type,
      points: item.points,
      time_limit_seconds: item.time_limit_seconds,
    })) ?? [],
  });
  const selectedCohort = cohorts.find((cohort) => cohort.id === Number(form.cohort));
  const branch = selectedCohort?.branch;
  function updateQuestion(id, values) {
    setForm((current) => ({
      ...current,
      questions: current.questions.map((question) =>
        question.id === id ? { ...question, ...values } : question,
      ),
    }));
  }
  async function addQuestionToAssessment(question, close) {
    const created = await onCreateQuestion(question, branch, selectedCohort?.is_shared ? selectedCohort.id : null);
    if (!created) return;
    setForm((current) => ({
      ...current,
      questions: [...current.questions, { ...created, points: 1, time_limit_seconds: 60 }],
    }));
    close();
  }
  return (
    <div className="max-w-3xl space-y-5">
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(form);
        }}
      >
      <ErrorMessage message={error} />
      <div className="space-y-4 border-y border-hub-line bg-white p-5">
        <Field label="Title">
          <input
            required
            className={inputClass}
            value={form.title}
            onChange={(event) =>
              setForm({ ...form, title: event.target.value })
            }
          />
        </Field>
        <Field label="Description">
          <textarea
            className={`${inputClass} py-2`}
            rows="2"
            value={form.description}
            onChange={(event) =>
              setForm({ ...form, description: event.target.value })
            }
          />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Cohort">
            <select
              required
              className={inputClass}
              value={form.cohort ?? ""}
              onChange={(event) =>
                setForm({
                  ...form,
                  cohort: Number(event.target.value),
                  session: null,
                  curriculum_topic: null,
                  questions: [],
                })
              }
            >
              <option value="">Choose a cohort</option>
              {cohorts.map((cohort) => (
                <option key={cohort.id} value={cohort.id}>
                  {cohort.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Session">
            <select
              required
              className={inputClass}
              value={form.session ?? ""}
              onChange={(event) => setForm({ ...form, session: Number(event.target.value) || null })}
            >
              <option value="">Choose a session</option>
              {sessions.filter((session) => session.cohort === Number(form.cohort)).map((session) => <option key={session.id} value={session.id}>{session.title}</option>)}
            </select>
          </Field>
          <Field label="Type">
            <select
              className={inputClass}
              value={form.assessment_type}
              onChange={(event) =>
                setForm({ ...form, assessment_type: event.target.value })
              }
            >
              <option value="QUIZ">Quiz</option>
              <option value="EXAM">Examination</option>
              {assessment.assessment_type === "THEORY" && <option value="THEORY" disabled>Choose Quiz or Examination</option>}
            </select>
          </Field>
          <Field label="Timing">
            <select
              className={inputClass}
              value={form.timing_mode}
              onChange={(event) =>
                setForm({ ...form, timing_mode: event.target.value })
              }
            >
              <option value="WHOLE">Whole assessment</option>
              <option value="PER_QUESTION">Per question</option>
            </select>
          </Field>
          {form.timing_mode === "WHOLE" && (
            <Field label="Time limit (minutes)">
              <input
                required
                type="number"
                min="0.01"
                step="any"
                className={inputClass}
                value={form.duration_seconds == null ? "" : Number(form.duration_seconds) / 60}
                onChange={(event) =>
                  setForm({
                    ...form,
                    duration_seconds: event.target.value === ""
                      ? ""
                      : Math.round(Number(event.target.value) * 60),
                  })
                }
              />
            </Field>
          )}
          <Field label="Attempt limit">
            <input
              required
              type="number"
              min="1"
              className={inputClass}
              value={form.attempt_limit}
              onChange={(event) =>
                setForm({ ...form, attempt_limit: event.target.value })
              }
            />
          </Field>
          <Field label="Deadline (optional)">
            <input
              type="datetime-local"
              className={inputClass}
              value={form.deadline_at ? form.deadline_at.slice(0, 16) : ""}
              onChange={(event) =>
                setForm({ ...form, deadline_at: event.target.value })
              }
            />
          </Field>
        </div>
        <fieldset>
          <legend className="text-sm font-semibold">Questions</legend>
          <div className="mt-2 flex justify-end">
            <button
              type="button"
              className="min-h-9 px-2 text-sm font-semibold text-hub-purple hover:bg-[#f5f3f6]"
              onClick={() => setAddingQuestion((current) => !current)}
            >
              {addingQuestion ? "Close question form" : "+ Create question"}
            </button>
          </div>
          <div className="mt-2 divide-y divide-hub-line border-y border-hub-line">
            {form.questions.length ? (
              form.questions.map((question, index) => (
                <div key={`${question.id}-${index}`} className="flex flex-wrap items-start justify-between gap-4 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{question.prompt}</p>
                    <div className="mt-3 grid gap-3 sm:grid-cols-2">
                      <Field label="Points">
                        <input
                          type="number"
                          min="0.01"
                          step="0.01"
                          className={inputClass}
                          value={question.points}
                          onChange={(event) => updateQuestion(question.id, { points: event.target.value })}
                        />
                      </Field>
                      {form.timing_mode === "PER_QUESTION" && (
                        <Field label="Time limit (minutes)">
                          <input
                            type="number"
                            min="0.01"
                            step="any"
                            className={inputClass}
                            value={question.time_limit_seconds == null || question.time_limit_seconds === ""
                              ? ""
                              : Number(question.time_limit_seconds) / 60}
                            onChange={(event) => updateQuestion(question.id, {
                              time_limit_seconds: event.target.value === ""
                                ? ""
                                : Math.round(Number(event.target.value) * 60),
                            })}
                          />
                        </Field>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove question ${index + 1}`}
                    title="Remove question"
                    className="grid size-10 shrink-0 place-items-center text-hub-muted hover:text-red-700"
                    onClick={() => setForm((current) => ({
                      ...current,
                      questions: current.questions.filter((item) => item.id !== question.id),
                    }))}
                  >
                    <Trash2 size={16} aria-hidden="true" />
                  </button>
                </div>
              ))
            ) : (
              <p className="py-4 text-sm text-hub-muted">No questions added yet.</p>
            )}
          </div>
        </fieldset>
      </div>
      <div className="flex gap-2">
        <button className={primaryClass} disabled={busy || form.assessment_type === "THEORY"}>
          Save draft
        </button>
        <button type="button" className={secondaryClass} onClick={onCancel}>
          Cancel
        </button>
      </div>
      </form>
      {addingQuestion && (
        <Drawer title="Add question" busy={busy} onClose={() => setAddingQuestion(false)}>
        {(close) =>
        <div className="p-4 sm:p-6">
        <QuestionEditor
          question={{}}
          user={user}
          busy={busy}
          error={error}
          branchId={branch}
          onCancel={close}
          onSave={(question) => addQuestionToAssessment(question, close)}
        />
        </div>}
        </Drawer>
      )}
    </div>
  );
}

export function StudentAssessments({
  snapshot,
  user,
  busy,
  onAction,
  onRefresh,
}) {
  const [attemptId, setAttemptId] = useState(null);
  const [selections, setSelections] = useState({});
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const attempt = snapshot.attempts.find((item) => item.id === attemptId);
  const assessment = snapshot.assessments.find(
    (item) => item.id === attempt?.assessment,
  );
  const question = attempt?.status === "IN_PROGRESS" ? attempt.question : null;
  const selectionKey = `${attemptId}-${question?.id}`;
  const isWritten = question?.question_type === "WRITTEN";
  const selected =
    selections[selectionKey] ??
    (question ? (isWritten ? attempt.answer_details?.find((answer) => answer.assessment_question === question.id)?.text_answer ?? "" : attempt.answers[question.id] ?? []) : []);
  function setSelected(value) {
    setSelections((current) => ({ ...current, [selectionKey]: value }));
  }
  const inProgress = attempt?.status === "IN_PROGRESS";
  useEffect(() => {
    if (!inProgress) return undefined;
    let ticks = 0;
    const timer = window.setInterval(() => {
      setNow(Date.now());
      ticks += 1;
      if (ticks % 5 === 0) onRefresh().catch((failure) => setError(failure.message));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [inProgress, onRefresh]);
  async function act(method, ...args) {
    setError("");
    try {
      const data = await onAction(method, ...args);
      return data;
    } catch (failure) {
      setError(failure.message);
      return null;
    }
  }
  if (attempt && assessment) {
    const deadlines = [attempt.deadline_at, attempt.question_deadline_at]
      .filter(Boolean)
      .map((deadline) => Date.parse(deadline));
    const seconds = deadlines.length
      ? Math.max(0, Math.ceil((Math.min(...deadlines) - now) / 1000))
      : 0;
    return (
      <div className="max-w-3xl space-y-5">
        <button
          type="button"
          onClick={() => setAttemptId(null)}
          className="flex items-center gap-2 text-sm font-semibold text-hub-purple"
        >
          <ArrowLeft size={16} />
          My assessments
        </button>
        <div className="flex flex-wrap justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">{assessment.title}</h1>
            <p className="mt-1 text-sm text-hub-muted">
              Attempt {attempt.attempt_number}
            </p>
          </div>
          {question && (
            <div className="text-right text-sm font-semibold tabular-nums">
              {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}{" "}
              remaining
            </div>
          )}
        </div>
        <ErrorMessage message={error} />
        {question ? (
          <div className="space-y-5 border-y border-hub-line bg-white p-5">
            <p className="text-xs font-semibold text-hub-muted">
              Question {attempt.current_question + 1} of{" "}
              {attempt.question_count}
            </p>
            <h2 className="text-lg font-semibold">{question.prompt}</h2>
            {isWritten ? <label className="block text-sm font-medium">Your answer<textarea className={`${inputClass} resize-y py-3`} rows={7} maxLength={10000} value={selected} onChange={(event) => setSelected(event.target.value)} /></label> : <div className="space-y-2">
              {question.options.map((option) => (
                <label
                  key={option.id}
                  className="flex min-h-12 items-center gap-3 border border-hub-line px-3 text-sm"
                >
                  <input
                    type={
                      question.question_type === "SINGLE" ? "radio" : "checkbox"
                    }
                    name="answer"
                    checked={selected.includes(option.id)}
                    onChange={(event) =>
                      setSelected(
                        question.question_type === "SINGLE"
                          ? [option.id]
                          : event.target.checked
                            ? [...selected, option.id]
                            : selected.filter((id) => id !== option.id),
                      )
                    }
                  />
                  {option.text}
                </label>
              ))}
            </div>}
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                className={primaryClass}
                onClick={() =>
                  act(
                    "answerAssessment",
                    attempt.id,
                    question.id,
                    selected,
                    "next",
                  )
                }
              >
                {attempt.current_question === attempt.question_count - 1
                  ? "Submit assessment"
                  : "Save and continue"}
              </button>
              <button
                type="button"
                disabled={busy}
                className={secondaryClass}
                onClick={() =>
                  act(
                    "answerAssessment",
                    attempt.id,
                    question.id,
                    selected,
                    "save",
                  )
                }
              >
                Save answer
              </button>
              <button
                type="button"
                disabled={busy}
                className={secondaryClass}
                onClick={() =>
                  act(
                    "answerAssessment",
                    attempt.id,
                    question.id,
                    selected,
                    "submit",
                  )
                }
              >
                Submit now
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 border-y border-hub-line bg-white p-5">
            <h2 className="text-lg font-semibold">
              {attempt.status === "TIMED_OUT"
                ? "Time expired"
                : "Assessment submitted"}
            </h2>
            <p className="text-sm">
              {assessment.results_released
                ? `Score: ${attempt.score} / ${attempt.max_score}`
                : "Your results are awaiting release."}
            </p>
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">My assessments</h1>
        <p className="mt-1 text-sm text-hub-muted">
          Quizzes and examinations for your cohorts
        </p>
      </div>
      <ErrorMessage message={error} />
      <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
        {snapshot.assessments.length ? (
          snapshot.assessments.map((item) => {
            const attempts = snapshot.attempts.filter(
              (entry) =>
                entry.assessment === item.id && entry.student === user.id,
            );
            const active = attempts.find(
              (entry) => entry.status === "IN_PROGRESS",
            );
            const closed =
              item.results_released ||
              (item.deadline_at && now >= Date.parse(item.deadline_at)) ||
              attempts.length >= item.attempt_limit;
            return (
              <div
                key={item.id}
                className="flex flex-wrap justify-between gap-4 p-4"
              >
                <div>
                  <p className="text-sm font-semibold">{item.title}</p>
                  <p className="mt-1 text-xs text-hub-muted">
                    {assessmentTypeLabels[item.assessment_type] ?? "Assessment"} ·{" "}
                    {item.question_count} questions · {attempts.length} of{" "}
                    {item.attempt_limit} attempts used
                  </p>
                  <div className="mt-2 flex flex-wrap gap-3">
                    {attempts
                      .filter((entry) => entry.status !== "IN_PROGRESS")
                      .map((entry) => (
                        <button
                          key={entry.id}
                          type="button"
                          onClick={() => setAttemptId(entry.id)}
                          className="text-xs font-semibold text-hub-purple underline"
                        >
                          Attempt {entry.attempt_number}
                          {item.results_released
                            ? `: ${entry.score} / ${entry.max_score}`
                            : ": awaiting results"}
                        </button>
                      ))}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy || (!active && closed)}
                  className={primaryClass}
                  onClick={async () => {
                    if (active) setAttemptId(active.id);
                    else {
                      const data = await act("startAssessment", item.id);
                      const started = data?.attempts
                        .filter(
                          (entry) =>
                            entry.assessment === item.id &&
                            entry.student === user.id,
                        )
                        .at(-1);
                      if (started) setAttemptId(started.id);
                    }
                  }}
                >
                  <ClipboardList size={16} />
                  {active
                    ? "Continue"
                    : closed
                      ? "Unavailable"
                      : "Start attempt"}
                </button>
              </div>
            );
          })
        ) : (
          <p className="p-5 text-sm text-hub-muted">
            No assessments are available yet.
          </p>
        )}
      </div>
    </div>
  );
}
