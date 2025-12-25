python sample_job.py
        │
        ▼
  if \__name__ == "\__main__"
        │
        ▼
     main()
        │
        ▼
   run_job(...)
        │
        ▼
    job(log, ctx)
        │
        ├─ returns normally → EXIT_OK
        │
        └─ raises AbortJobError
               │
               ▼
       caught by run_job()
               │
               ▼
        EXIT_ABORTED
