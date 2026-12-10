# Allocator and serving state

A SQLite database keeps window evidence, resources, models, worker attempts and mounted routes. The database runs in WAL mode with foreign-key validation. A writing session reserves ownership before reading any rows it might update. Allocation and release changes, queue writes and their audit entries commit together. A failed destination claim therefore leaves the original source lease intact.

The artifact catalog stores canonical rational values and an exact digest. Snapshot exports bind the image fingerprint and prepared page count to the previous attempt. A portable snapshot only resumes the catalogued build. Deferred requests carry their original identity in a persistent queue and get a fresh attempt when admitted.

The observation receiver handles independent worker clocks and one terminal report per historical attempt. Sealing captures settings and normalized evidence before the desk cites that window in a handback. The forecast dashboard and evidence inventory are read operations.

Serving separates receipt from publication. Mounting selects the catalogued build and execution address from a worker reply, and leaves an audit record of the installation. The local inference probe evaluates the registered numeric artifact and returns the score, model digest, slot, epoch and attempt used for routing. This makes allocator and route behaviour observable without accelerator or network dependencies.
