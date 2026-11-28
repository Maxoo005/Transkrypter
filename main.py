import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from transkrypter.gui import main

    main()
